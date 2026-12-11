locals {
  azs = slice(data.aws_availability_zones.available.names, 0, 2)

  ami_id = data.aws_ami.al2023.id

  ecr_registry = split("/", aws_ecr_repository.app.repository_url)[0]
  app_image    = var.app_image != "" ? var.app_image : "${aws_ecr_repository.app.repository_url}:${var.app_image_tag}"

  # Public ECR mirrors of the official images (avoids Docker Hub anonymous pull limits).
  redis_image = "public.ecr.aws/docker/library/redis:7.4.1"
  mongo_image = "public.ecr.aws/docker/library/mongo:7.0.14"

  app_env = merge(
    {
      ENV                    = "production"
      LIMIT_CONCURRENCY      = "0"
      LOG_LEVEL              = var.log_level
      REQUEST_TIMING_ENABLED = "false"
      JWT_SECRET_KEY         = random_password.jwt.result
      SMTP_USERNAME          = var.smtp_username
      SMTP_PASSWORD          = var.smtp_password
      SMTP_FROM_EMAIL        = var.smtp_from_email
      MONGO_URI              = local.mongo_uri
      MONGO_DB               = var.mongo_db_name
      MONGO_USER             = ""
      MONGO_PASSWORD         = ""
      MONGO_MAX_POOL_SIZE    = tostring(var.mongo_max_pool_size)
      REDIS_URL              = local.redis_url
      REDIS_MAX_CONNECTIONS  = tostring(var.redis_max_connections)
      RANKING_BACKEND        = var.ranking_backend
      RANKING_BOARD_SET      = var.ranking_board_set
      BENCH_GAME_SLUG        = var.bench_game_slug
      INTERNAL_API_ENABLED   = tostring(var.internal_api_enabled)
    },
    var.extra_app_env
  )

  redis_url = "redis://${aws_instance.redis.private_ip}:6379/0"
  mongo_uri = "mongodb://${aws_instance.mongo.private_ip}:27017/${var.mongo_db_name}"

  # Where Locust should send traffic.
  target_host = var.enable_autoscaling ? "http://${one(aws_lb.app[*].dns_name)}" : "http://${one(aws_instance.nginx[*].private_ip)}"

  # Address your own machine uses (null until you set client_cidr_blocks).
  public_target_host = length(var.client_cidr_blocks) == 0 ? null : (
    var.enable_autoscaling ? "http://${one(aws_lb.app[*].dns_name)}" : "http://${one(aws_eip.nginx[*].public_ip)}"
  )
}

resource "random_password" "jwt" {
  length  = 48
  special = false
}
