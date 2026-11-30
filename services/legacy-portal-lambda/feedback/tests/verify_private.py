"""Verify the network and IAM path of the dedicated Wave 1 stacks before replay."""

import argparse
import json
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def aurora_writer(rds, cluster_arn):
    cluster_id = cluster_arn.split(":cluster:", 1)[1]
    cluster, = rds.describe_db_clusters(DBClusterIdentifier=cluster_id)["DBClusters"]
    writer, = (member["DBInstanceIdentifier"] for member in cluster["DBClusterMembers"] if member["IsClusterWriter"])
    instance, = rds.describe_db_instances(DBInstanceIdentifier=writer)["DBInstances"]
    return instance


def write_evidence(serverless, java, aws, output):
    network = serverless["private_ec2"]
    gateway = serverless["feedback_private_stage"]
    event = serverless["feedback_event_path"]
    ec2, elb, apigw, rds = (aws.client(name) for name in ("ec2", "elbv2", "apigateway", "rds"))
    vpc_id = network["vpc_id"]
    arn = java["target_group_arn"]
    target = java["instance_id"]
    instance, = ec2.describe_instances(InstanceIds=[target])["Reservations"][0]["Instances"]
    alb_arn, = elb.describe_target_groups(TargetGroupArns=[arn])["TargetGroups"][0]["LoadBalancerArns"]
    alb, = elb.describe_load_balancers(LoadBalancerArns=[alb_arn])["LoadBalancers"]
    endpoint, = ec2.describe_vpc_endpoints(VpcEndpointIds=[gateway["vpc_endpoint_id"]])["VpcEndpoints"]
    rds_instance = aurora_writer(rds, serverless["aurora_cluster_arn"])
    check(instance["VpcId"] == alb["VpcId"] == endpoint["VpcId"] == rds_instance["DBSubnetGroup"]["VpcId"] == vpc_id,
          "network components are not in the run VPC")
    check("PublicIpAddress" not in instance and alb["Scheme"] == "internal"
          and not rds_instance["PubliclyAccessible"] and endpoint["State"] == "available"
          and endpoint["PrivateDnsEnabled"] and endpoint["ServiceName"].endswith(".execute-api"),
          "private instance, ALB, RDS or VPCE assertion failed")
    nics = ec2.describe_network_interfaces(NetworkInterfaceIds=endpoint["NetworkInterfaceIds"])["NetworkInterfaces"]
    addresses = [instance["PrivateIpAddress"]] + [nic["PrivateIpAddress"] for nic in nics]
    check(all(ip_address(addr).is_private for addr in addresses) and not any(nic.get("Association") for nic in nics),
          "nonprivate instance or VPCE address")
    subnets = {instance["SubnetId"], *endpoint["SubnetIds"],
               *(zone["SubnetId"] for zone in alb["AvailabilityZones"]),
               *(subnet["SubnetIdentifier"] for subnet in rds_instance["DBSubnetGroup"]["Subnets"])}
    tables = ec2.describe_route_tables(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])["RouteTables"]
    routes = {}
    for subnet in subnets:
        matching = [t for t in tables if any(a.get("SubnetId") == subnet for a in t["Associations"])]
        table, = matching or [t for t in tables if any(a.get("Main") for a in t["Associations"])]
        for route in table["Routes"]:
            check(not route.get("NatGatewayId") and not route.get("GatewayId", "").startswith("igw-")
                  and route.get("DestinationCidrBlock") != "0.0.0.0/0"
                  and route.get("DestinationIpv6CidrBlock") != "::/0", "subnet has a nonprivate route")
        routes[subnet] = {"table": table["RouteTableId"], "routes": table["Routes"]}
    api_id = urlsplit(gateway["url"]).hostname.split(".")[0]
    api = apigw.get_rest_api(restApiId=api_id)
    check(api["endpointConfiguration"]["types"] == ["PRIVATE"]
          and api["endpointConfiguration"]["vpcEndpointIds"] == [endpoint["VpcEndpointId"]],
          "private REST API is not associated with the run endpoint")
    raw_policy = api["policy"]
    try:
        policy = json.loads(raw_policy)
    except json.JSONDecodeError:
        policy = json.loads(json.loads(f'"{raw_policy}"'))
    check(any(rule["Effect"] == "Deny" and rule.get("Condition", {}).get("StringNotEquals", {})
              .get("aws:SourceVpce") in (endpoint["VpcEndpointId"], [endpoint["VpcEndpointId"]])
              for rule in policy["Statement"]), "REST policy is not locked to the run endpoint")
    stage = apigw.get_stage(restApiId=api_id, stageName="feedback")
    access = stage["accessLogSettings"]
    check(access["destinationArn"].endswith(gateway["access_logs"]) and
          {"requestId", "stage", "status", "resourcePath", "routeKey"} <= json.loads(access["format"]).keys(),
          "feedback stage access logging is missing required fields")
    methods = {}
    for path in apigw.get_resources(restApiId=api_id, embed=["methods"])["items"]:
        for method, config in path.get("resourceMethods", {}).items():
            integration = apigw.get_integration(restApiId=api_id, resourceId=path["id"], httpMethod=method)
            check(config["authorizationType"] == "AWS_IAM" and integration["type"] == "AWS_PROXY"
                  and f"/functions/{event['aliases']['api']}/invocations" in integration["uri"],
                  "route does not use IAM or proxy to the feedback alias")
            methods[f"{method} {path['path']}"] = config["authorizationType"]
    check(set(methods) == {"POST /api/feedback", "GET /api/feedback", "GET /api/feedback/average-rating"},
          "unexpected feedback routes")
    health = elb.describe_target_health(TargetGroupArn=arn)["TargetHealthDescriptions"]
    check(any(row["Target"]["Id"] == target and row["TargetHealth"]["State"] == "healthy" for row in health),
          "private Java target is not healthy")
    output.write_text(json.dumps({
        "vpc": vpc_id, "routes": routes, "private_addresses": addresses,
        "java_instance": target, "java_alb": alb["DNSName"], "java_alb_scheme": alb["Scheme"],
        "java_target_health": health, "rds_public": rds_instance["PubliclyAccessible"],
        "databases": {"java": network["db_name"], "lambda": serverless["db_name"]},
        "rest_api": api_id, "vpce": endpoint["VpcEndpointId"], "policy": policy,
        "methods": methods, "stage": stage["stageName"], "access_logs": access,
        "event_path": event,
    }, indent=2) + "\n")


def main():
    import boto3

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("serverless", type=Path)
    ap.add_argument("ec2", type=Path)
    ap.add_argument("out", type=Path)
    args = ap.parse_args()
    write_evidence(
        *({key: obj["value"] for key, obj in json.loads(path.read_text()).items()}
          for path in (args.serverless, args.ec2)),
        boto3.Session(), args.out,
    )
    print("Verified private network, IAM method routes, access-log configuration and Java ALB target.")


if __name__ == "__main__":
    main()
