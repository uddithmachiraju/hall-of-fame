output "endpoint" {
  value = aws_elasticache_cluster.hof_redis_cluster.cache_nodes[0].address
}

output "url" {
  value = "redis://${aws_elasticache_cluster.hof_redis_cluster.cache_nodes[0].address}:6379/0"
}
