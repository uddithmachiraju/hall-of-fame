# One launch template describes the app instance. Fixed mode launches instances from it directly;
# autoscaling mode hands it to the Auto Scaling group.
resource "aws_launch_template" "app" {
  name_prefix            = "${var.name_prefix}-app-"
  image_id               = local.ami_id
  instance_type          = var.app_instance_type
  key_name               = var.key_name
  ebs_optimized          = true
  vpc_security_group_ids = [aws_security_group.app.id]
  update_default_version = true

  iam_instance_profile {
    name = aws_iam_instance_profile.ec2.name
  }

  monitoring {
    enabled = true # 1-minute CloudWatch metrics so autoscaling reacts quickly
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }

  block_device_mappings {
    device_name = "/dev/xvda"

    ebs {
      volume_size           = var.root_volume_gb
      volume_type           = "gp3"
      encrypted             = true
      delete_on_termination = true
    }
  }

  user_data = base64encode(templatefile("${path.module}/templates/app_user_data.sh.tftpl", {
    region       = var.region
    ecr_registry = local.ecr_registry
    image        = local.app_image
    workers      = var.app_workers
    env          = local.app_env
  }))

  tag_specifications {
    resource_type = "instance"
    tags          = { Name = "${var.name_prefix}-app", Role = "app" }
  }

  tag_specifications {
    resource_type = "volume"
    tags          = { Name = "${var.name_prefix}-app", Role = "app" }
  }
}

resource "aws_instance" "app" {
  count = var.enable_autoscaling ? 0 : var.app_instance_count

  subnet_id = aws_subnet.a.id

  launch_template {
    id      = aws_launch_template.app.id
    version = aws_launch_template.app.latest_version
  }

  tags = { Name = "${var.name_prefix}-app-${count.index + 1}", Role = "app" }
}
