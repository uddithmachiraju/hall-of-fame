output "dns_name" {
  value = aws_lb.hof_alb.dns_name
}

output "target_group_arn" {
  value = aws_lb_target_group.hof_target_group.arn
}
