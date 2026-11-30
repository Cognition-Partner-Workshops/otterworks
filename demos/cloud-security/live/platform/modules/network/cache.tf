resource "aws_elasticache_subnet_group" "cache" {
  name       = "${var.name}-cache-subnets"
  subnet_ids = local.subnet_ids.data
}

resource "aws_elasticache_user" "disabled_default" {
  user_id       = "${var.name}-redis-disabled"
  user_name     = "default"
  access_string = "off ~* -@all"
  engine        = "redis"

  authentication_mode {
    type = "no-password-required"
  }
}

resource "aws_elasticache_user" "app" {
  user_id       = "${var.name}-redis-app"
  user_name     = "${var.name}-redis-app"
  access_string = "on ~* +@all"
  engine        = "redis"

  authentication_mode {
    type = "iam"
  }
}

resource "aws_elasticache_user_group" "cache" {
  engine        = "redis"
  user_group_id = "${var.name}-redis"
  user_ids      = [aws_elasticache_user.disabled_default.user_id, aws_elasticache_user.app.user_id]
}

resource "aws_elasticache_replication_group" "cache" {
  replication_group_id       = "${var.name}-redis"
  description                = "Reconciliation lookup cache"
  node_type                  = "cache.t4g.micro"
  num_cache_clusters         = 1
  engine                     = "redis"
  engine_version             = "7.1"
  at_rest_encryption_enabled = true
  transit_encryption_enabled = true
  transit_encryption_mode    = "required"
  subnet_group_name          = aws_elasticache_subnet_group.cache.name
  security_group_ids         = [aws_security_group.cache.id]
  user_group_ids             = [aws_elasticache_user_group.cache.user_group_id]
}

output "redis_connect_resource_arns" {
  value = [aws_elasticache_replication_group.cache.arn, aws_elasticache_user.app.arn]
}

output "redis_username" {
  value = aws_elasticache_user.app.user_name
}
