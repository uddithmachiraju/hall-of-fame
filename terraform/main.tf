
# Secret used by the app to sign login tokens
resource "random_password" "jwt" {
  length  = 48
  special = false
}

# Latest Amazon Linux 2023 image
data "aws_ami" "al2023" {
  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-2023.*-x86_64"]
  }
}

# Configuration for the backend and worker EC2 instances, Auto Scaling Group, and related resources.
locals {
  image = "${module.ecr.repository_url}:${var.image_tag}"

  # Environment variables for the backend and the worker
  app_env = {
    ENV             = "production"
    APP_BASE_URL    = "http://${module.alb.dns_name}"
    JWT_SECRET_KEY  = random_password.jwt.result
    MONGO_URI       = module.mongodb.connection_uri
    MONGO_USER      = ""
    MONGO_PASSWORD  = ""
    REDIS_URL       = module.redis.url
    REDIS_PASSWORD  = ""
    SMTP_USERNAME   = var.smtp_username
    SMTP_PASSWORD   = var.smtp_password
    SMTP_FROM_EMAIL = var.smtp_from_email
  }
}

# Two availability zones for the subnets
data "aws_availability_zones" "available" {
  state = "available"
}

# Allocate a static Elastic IP address for the load testing instance
resource "aws_eip" "load_test" {
  domain = "vpc"
}

# Associate the Elastic IP with the load testing EC2 instance
resource "aws_eip_association" "load_test" {
  instance_id   = module.load_test.instance_id
  allocation_id = aws_eip.load_test.id
}

# Network module (VPC, subnets, and internet gateway)
module "network" {
  source = "./modules/network"

  name_prefix = var.name_prefix
  azs         = slice(data.aws_availability_zones.available.names, 0, 2)
}

# Security module
module "security" {
  source = "./modules/security"

  name_prefix        = var.name_prefix
  vpc_id             = module.network.vpc_id
  client_cidr_blocks = var.client_cidr_blocks
  loadgen_public_ip  = aws_eip.load_test.public_ip
}

# Application Load Balancer module
module "alb" {
  source = "./modules/alb"

  name_prefix = var.name_prefix

  # outputs of modules
  vpc_id            = module.network.vpc_id
  subnet_ids        = module.network.public_subnet_ids
  security_group_id = module.security.alb_sg_id
}

# Elasticache Redis module
module "redis" {
  source = "./modules/redis"

  name_prefix       = var.name_prefix
  subnet_ids        = module.network.public_subnet_ids
  security_group_id = module.security.redis_sg_id
  node_type         = var.redis_node_type
}

# IAM module
module "iam" {
  source = "./modules/iam"

  name_prefix = var.name_prefix
}

# MongoDB module
module "mongodb" {
  source = "./modules/mongodb"

  name_prefix       = var.name_prefix
  ami_id            = data.aws_ami.al2023.id
  instance_type     = var.mongo_instance_type
  key_name          = var.key_name
  subnet_id         = module.network.public_subnet_ids[0]
  security_group_id = module.security.mongo_sg_id
}

# ECR module for the backend image
module "ecr" {
  source = "./modules/ecr"

  name_prefix = var.name_prefix
}

# Application module (EC2 instances and Auto Scaling Group)
module "backend" {
  source = "./modules/app"

  name                  = "backend"
  name_prefix           = var.name_prefix
  ami_id                = data.aws_ami.al2023.id
  instance_type         = var.app_instance_type
  key_name              = var.key_name
  subnet_ids            = module.network.public_subnet_ids
  security_group_id     = module.security.app_sg_id
  instance_profile_name = module.iam.instance_profile_name
  region                = var.region
  image                 = local.image
  env                   = local.app_env
  min_size              = var.asg_min_size
  max_size              = var.asg_max_size
  target_group_arns     = [module.alb.target_group_arn]
  scale_on_cpu          = true
}

# Worker module (EC2 instances and Auto Scaling Group)
module "worker" {
  source = "./modules/app"

  name                  = "worker"
  name_prefix           = var.name_prefix
  ami_id                = data.aws_ami.al2023.id
  instance_type         = var.worker_instance_type
  key_name              = var.key_name
  subnet_ids            = module.network.public_subnet_ids
  security_group_id     = module.security.app_sg_id
  instance_profile_name = module.iam.instance_profile_name
  region                = var.region
  image                 = local.image
  command               = "python -m src.worker.redis_worker"
  env                   = local.app_env
  min_size              = 1
  max_size              = 1
}


module "load_test" {
  source = "./modules/load_test"

  name_prefix       = var.name_prefix
  ami_id            = data.aws_ami.al2023.id
  instance_type     = "c6i.2xlarge"
  key_name          = var.key_name
  subnet_id         = module.network.public_subnet_ids[0]
  security_group_id = module.security.loadgen_sg_id
}
