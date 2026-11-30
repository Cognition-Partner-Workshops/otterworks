import argparse
from ipaddress import ip_address
import socket

import psycopg


def port_number(value):
    port = int(value)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def parse_args():
    parser = argparse.ArgumentParser(description="Verify the sandbox PostgreSQL ingress over existing tunnels.")
    parser.add_argument("--db-host", required=True)
    parser.add_argument("--db-name", required=True)
    parser.add_argument("--db-user", required=True)
    parser.add_argument("--ca-file", required=True)
    parser.add_argument("--approved-port", type=port_number, required=True)
    parser.add_argument("--alternate-port", type=port_number, required=True)
    parser.add_argument("--approved-client-address", type=ip_address, required=True)
    args = parser.parse_args()
    if args.approved_port == args.alternate_port:
        parser.error("the two workloads require distinct tunnel ports")
    return args


def connect(args, loopback, port):
    return psycopg.connect(
        host=args.db_host, hostaddr=loopback, port=port,
        dbname=args.db_name, user=args.db_user, connect_timeout=8,
        sslmode="verify-full", sslrootcert=args.ca_file, gssencmode="disable",
    )


def check_approved(args, loopback):
    try:
        with connect(args, loopback, args.approved_port) as db:
            if not db.pgconn.ssl_in_use:
                print("Approved: FAIL — PostgreSQL connection did not use TLS")
                return False
            result = db.execute(
                "SELECT current_user, host(inet_client_addr()), count(*) "
                "FROM public.synthetic_ledger"
            ).fetchone()
    except psycopg.Error:
        print("Approved: FAIL — verified TLS connection or synthetic row read failed")
        return False
    if result != (args.db_user, str(args.approved_client_address), 3):
        print("Approved: FAIL — unexpected database user, client address, or row count")
        return False
    print("Approved: PASS — TLS verify-full, expected client address, 3 rows")
    return True


def check_alternate(args, loopback):
    try:
        with socket.create_connection((loopback, args.alternate_port), timeout=2):
            pass
    except OSError:
        print("Alternate: FAIL — local tunnel listener was not reachable")
        return False

    try:
        with connect(args, loopback, args.alternate_port):
            print("Alternate: FAIL — PostgreSQL connection unexpectedly succeeded")
    except psycopg.OperationalError as exc:
        if "timeout expired" in str(exc).lower():
            print("Alternate: PASS — tunnel listener reached; PostgreSQL connection timed out")
            return True
        print("Alternate: FAIL — PostgreSQL connection failed without the expected timeout")
    except psycopg.Error:
        print("Alternate: FAIL — PostgreSQL probe did not reach the expected timeout")
    return False


def main():
    args = parse_args()
    try:
        loopback = socket.gethostbyname("localhost")
        if not ip_address(loopback).is_loopback:
            raise ValueError
    except (OSError, ValueError):
        print("FAIL — localhost did not resolve to a loopback address")
        return 1
    if not check_approved(args, loopback):
        return 1
    return 0 if check_alternate(args, loopback) else 1


if __name__ == "__main__":
    raise SystemExit(main())
