resource "aws_instance" "redis" {
  ami                    = local.ami_id
  instance_type          = var.redis_instance_type
  subnet_id              = aws_subnet.a.id
  vpc_security_group_ids = [aws_security_group.redis.id]
  iam_instance_profile   = aws_iam_instance_profile.ec2.name
  key_name               = var.key_name
  ebs_optimized          = true
  monitoring             = true

  user_data = templatefile("${path.module}/templates/redis_user_data.sh.tftpl", {
    image = local.redis_image
  })
  user_data_replace_on_change = true

  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }

  root_block_device {
    volume_size = var.root_volume_gb
    volume_type = "gp3"
    encrypted   = true
  }

  tags = { Name = "${var.name_prefix}-redis", Role = "redis" }

  lifecycle {
    ignore_changes = [ami]
  }
}

resource "aws_instance" "mongo" {
  ami                    = local.ami_id
  instance_type          = var.mongo_instance_type
  subnet_id              = aws_subnet.a.id
  vpc_security_group_ids = [aws_security_group.mongo.id]
  iam_instance_profile   = aws_iam_instance_profile.ec2.name
  key_name               = var.key_name
  ebs_optimized          = true
  monitoring             = true

  user_data = templatefile("${path.module}/templates/mongo_user_data.sh.tftpl", {
    image    = local.mongo_image
    cache_gb = var.mongo_cache_gb
  })
  user_data_replace_on_change = true

  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }

  root_block_device {
    volume_size = var.root_volume_gb
    volume_type = "gp3"
    encrypted   = true
  }

  tags = { Name = "${var.name_prefix}-mongo", Role = "mongo" }

  lifecycle {
    ignore_changes = [ami]
  }
}
