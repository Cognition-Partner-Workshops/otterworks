resource "aws_elasticache_subnet_group" "cache" {
  name       = "${var.name}-cache-subnets"
  subnet_ids = [for subnet in aws_subnet.private : subnet.id]
}

resource "aws_elasticache_replication_group" "cache" {
  replication_group_id       = "${var.name}-redis"
  description                = "Reconciliation lookup cache"
  node_type                  = "cache.t4g.micro"
  num_cache_clusters         = 1
  engine                     = "redis"
  at_rest_encryption_enabled = true
  transit_encryption_enabled = true
  auth_token                 = var.redis_auth_token
  auth_token_update_strategy = var.redis_auth_token != null ? "ROTATE" : null
  subnet_group_name          = aws_elasticache_subnet_group.cache.name
  security_group_ids         = [aws_security_group.cache.id]
}
