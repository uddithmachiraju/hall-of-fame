output "app_url" {
  description = "URL to access the backend application"
  value       = "http://${module.alb.dns_name}"
}

output "ecr_repository_url" {
  description = "URL of the ECR repository for the backend image"
  value       = module.ecr.repository_url
}

output "mongo_public_ip" {
  description = "Public IP address of the MongoDB instance"
  value       = module.mongodb.public_ip
}

output "redis_endpoint" {
  description = "Endpoint for the Redis instance"
  value       = module.redis.endpoint
}

output "push_image" {
  description = "commands to push the backend image to ECR"
  value       = <<-EOT
    aws ecr get-login-password --region ${var.region} | docker login --username AWS --password-stdin ${split("/", module.ecr.repository_url)[0]}
    docker build -t ${local.image} .
    docker push ${local.image}
  EOT
}

output "locust_instance_id" {
  value = module.load_test.instance_id
}

output "locust_public_ip" {
  value = module.load_test.public_ip
}
