output "ecr_repository_url" {
  description = "Push your app image here."
  value       = aws_ecr_repository.app.repository_url
}

output "target_host" {
  description = "Base URL Locust should hit (nginx private IP, or the internal ALB DNS name)."
  value       = local.target_host
}

output "app_private_ips" {
  description = "Fixed-mode app instance IPs (empty in autoscaling mode)."
  value       = aws_instance.app[*].private_ip
}

output "redis_private_ip" {
  value = aws_instance.redis.private_ip
}

output "mongo_private_ip" {
  value = aws_instance.mongo.private_ip
}

output "redis_url" {
  value = local.redis_url
}

output "mongo_uri" {
  value = local.mongo_uri
}

output "jwt_secret_key" {
  description = "Same JWT secret the app instances use; needed to mint test tokens. Read with: terraform output -raw jwt_secret_key"
  value       = random_password.jwt.result
  sensitive   = true
}

output "ssm_connect_commands" {
  description = "Open a shell on any instance without SSH."
  value = merge(
    { redis = "aws ssm start-session --region ${var.region} --target ${aws_instance.redis.id}" },
    { mongo = "aws ssm start-session --region ${var.region} --target ${aws_instance.mongo.id}" },
    { for i, inst in aws_instance.loadgen : "locust-${i + 1}" => "aws ssm start-session --region ${var.region} --target ${inst.id}" },
    { for i, inst in aws_instance.app : "app-${i + 1}" => "aws ssm start-session --region ${var.region} --target ${inst.id}" },
    { for i, inst in aws_instance.nginx : "nginx" => "aws ssm start-session --region ${var.region} --target ${inst.id}" },
  )
}

output "target_host_public" {
  description = "Host to put in your load script (null until you set client_cidr_blocks)."
  value       = local.public_target_host
}

output "ssm_port_forward_commands" {
  description = "Reach Redis/Mongo from your own machine without opening any port (run each in its own terminal)."
  value = {
    redis = "aws ssm start-session --region ${var.region} --target ${aws_instance.redis.id} --document-name AWS-StartPortForwardingSession --parameters '{\"portNumber\":[\"6379\"],\"localPortNumber\":[\"6380\"]}'   # then use localhost:6380"
    mongo = "aws ssm start-session --region ${var.region} --target ${aws_instance.mongo.id} --document-name AWS-StartPortForwardingSession --parameters '{\"portNumber\":[\"27017\"],\"localPortNumber\":[\"27018\"]}'   # then use localhost:27018"
  }
}

output "vcpu_peak" {
  description = "Peak vCPUs this configuration can use (compare with your AWS quota)."
  value       = local.vcpu_peak
}

output "next_steps" {
  value = <<-EOT
    1. Build and push the app image (run in the backend folder that contains your Dockerfile):
         aws ecr get-login-password --region ${var.region} | docker login --username AWS --password-stdin ${local.ecr_registry}
         docker build --platform linux/amd64 -t ${aws_ecr_repository.app.repository_url}:${var.app_image_tag} .
         docker push ${aws_ecr_repository.app.repository_url}:${var.app_image_tag}
       App instances keep retrying the pull for ~30 minutes after boot, so you can push after `terraform apply`.
    2. Host for your load script (workflow.py): ${local.public_target_host != null ? local.public_target_host : "NOT REACHABLE YET - set client_cidr_blocks = [\"<your-public-ip>/32\"] in terraform.tfvars and run terraform apply again"}
       Quick check from your machine:  curl -i <host>/openapi.json   (expect HTTP 200)
    3. Redis and Mongo are private. To reach them from your machine, see: terraform output ssm_port_forward_commands
    4. Peak vCPU use of this setup: ${local.vcpu_peak} (your configured quota: ${var.vcpu_quota})
    5. When finished:  terraform destroy
  EOT
}
