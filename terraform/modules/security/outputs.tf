output "alb_sg_id" {
  value = aws_security_group.alb.id
}

output "app_sg_id" {
  value = aws_security_group.app.id
}

output "redis_sg_id" {
  value = aws_security_group.redis.id
}

output "mongo_sg_id" {
  value = aws_security_group.mongo.id
}
