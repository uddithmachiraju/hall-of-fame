
# Redis subnet group
resource "aws_elasticache_subnet_group" "hof_redis_subnet_group" {
  name       = "${var.name_prefix}-redis"
  subnet_ids = var.subnet_ids
}

# Create a redis cluster
resource "aws_elasticache_cluster" "hof_redis_cluster" {
  cluster_id           = "${var.name_prefix}-redis"
  engine               = "redis"
  engine_version       = "7.1"
  parameter_group_name = "default.redis7"
  node_type            = var.node_type
  num_cache_nodes      = 1
  port                 = 6379
  subnet_group_name    = aws_elasticache_subnet_group.hof_redis_subnet_group.name
  security_group_ids   = [var.security_group_id]
}
