output "alb_sg_id" {
  value = aws_security_group.alb_sg.id
}

output "app_sg_id" {
  value = aws_security_group.backend_sg.id
}

output "redis_sg_id" {
  value = aws_security_group.redis_sg.id
}

output "mongo_sg_id" {
  value = aws_security_group.mongo_sg.id
}

output "loadgen_sg_id" {
  value = aws_security_group.loadgen_sg.id
}
