
locals {
  registry = split("/", var.image)[0]
}

# Create a launch template for the EC2 instances
resource "aws_launch_template" "app_template" {
  name_prefix            = "${var.name_prefix}-${var.name}-"
  image_id               = var.ami_id
  instance_type          = var.instance_type
  key_name               = var.key_name
  vpc_security_group_ids = [var.security_group_id]

  # Add the IAM profile for ECR pulling
  iam_instance_profile {
    name = var.instance_profile_name
  }

  # Add a block device mapping for the root volume
  block_device_mappings {
    device_name = "/dev/xvda"

    ebs {
      volume_size = 30
      volume_type = "gp3"
    }
  }

  # Add user data to run the Docker container
  user_data = base64encode(templatefile("${path.module}/templates/user_data.sh.tftpl", {
    region   = var.region
    registry = local.registry
    image    = var.image
    command  = var.command
    env      = var.env
  }))
}

# Create an Auto Scaling Group for the EC2 instances
resource "aws_autoscaling_group" "this" {
  name                = "${var.name_prefix}-${var.name}"
  min_size            = var.min_size
  max_size            = var.max_size
  vpc_zone_identifier = var.subnet_ids
  target_group_arns   = var.target_group_arns

  health_check_type         = length(var.target_group_arns) > 0 ? "ELB" : "EC2"
  health_check_grace_period = 1800

  wait_for_capacity_timeout = "0"

  launch_template {
    id      = aws_launch_template.app_template.id
    version = "$Latest"
  }

  tag {
    key                 = "Name"
    value               = "${var.name_prefix}-${var.name}"
    propagate_at_launch = true
  }
}

# Create an Auto Scaling policy for CPU utilization to scale the Auto Scaling Group
resource "aws_autoscaling_policy" "cpu" {
  count = var.scale_on_cpu ? 1 : 0

  name                   = "${var.name_prefix}-${var.name}-cpu"
  autoscaling_group_name = aws_autoscaling_group.this.name
  policy_type            = "TargetTrackingScaling"

  # Use a target tracking policy to scale based on average CPU utilization (60%)
  target_tracking_configuration {
    predefined_metric_specification {
      predefined_metric_type = "ASGAverageCPUUtilization"
    }

    target_value = 60
  }
}
