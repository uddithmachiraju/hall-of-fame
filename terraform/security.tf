# Instances get public IPs only so they can reach the internet (docker pulls, SSM).
# Inbound traffic is restricted by security-group references: nothing is open to the internet.

resource "aws_security_group" "loadgen" {
  name        = "${var.name_prefix}-loadgen"
  description = "Locust load generators"
  vpc_id      = aws_vpc.main.id
}

resource "aws_security_group" "nginx" {
  name        = "${var.name_prefix}-nginx"
  description = "nginx load balancer (fixed mode)"
  vpc_id      = aws_vpc.main.id
}

resource "aws_security_group" "alb" {
  name        = "${var.name_prefix}-alb"
  description = "Internal ALB (autoscaling mode)"
  vpc_id      = aws_vpc.main.id
}

resource "aws_security_group" "app" {
  name        = "${var.name_prefix}-app"
  description = "Application instances"
  vpc_id      = aws_vpc.main.id
}

resource "aws_security_group" "redis" {
  name        = "${var.name_prefix}-redis"
  description = "Redis"
  vpc_id      = aws_vpc.main.id
}

resource "aws_security_group" "mongo" {
  name        = "${var.name_prefix}-mongo"
  description = "MongoDB"
  vpc_id      = aws_vpc.main.id
}

locals {
  all_sgs = {
    loadgen = aws_security_group.loadgen.id
    nginx   = aws_security_group.nginx.id
    alb     = aws_security_group.alb.id
    app     = aws_security_group.app.id
    redis   = aws_security_group.redis.id
    mongo   = aws_security_group.mongo.id
  }

  # SG pairs for the ingress rules below: name => { target SG, source SG, port }
  sg_rules = {
    nginx_from_loadgen = { target = aws_security_group.nginx.id, source = aws_security_group.loadgen.id, port = 80 }
    alb_from_loadgen   = { target = aws_security_group.alb.id, source = aws_security_group.loadgen.id, port = 80 }
    app_from_nginx     = { target = aws_security_group.app.id, source = aws_security_group.nginx.id, port = 8000 }
    app_from_alb       = { target = aws_security_group.app.id, source = aws_security_group.alb.id, port = 8000 }
    app_from_loadgen   = { target = aws_security_group.app.id, source = aws_security_group.loadgen.id, port = 8000 }
    redis_from_app     = { target = aws_security_group.redis.id, source = aws_security_group.app.id, port = 6379 }
    redis_from_loadgen = { target = aws_security_group.redis.id, source = aws_security_group.loadgen.id, port = 6379 }
    mongo_from_app     = { target = aws_security_group.mongo.id, source = aws_security_group.app.id, port = 27017 }
    mongo_from_loadgen = { target = aws_security_group.mongo.id, source = aws_security_group.loadgen.id, port = 27017 }
  }

  # Every SG may get SSH from the admin CIDRs (empty list = no SSH rules at all).
  ssh_rules = {
    for pair in setproduct(keys(local.all_sgs), var.admin_cidr_blocks) :
    "${pair[0]}-${pair[1]}" => { sg = local.all_sgs[pair[0]], cidr = pair[1] }
  }
}

resource "aws_vpc_security_group_ingress_rule" "from_sg" {
  for_each = local.sg_rules

  security_group_id            = each.value.target
  referenced_security_group_id = each.value.source
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
}

resource "aws_vpc_security_group_ingress_rule" "ssh" {
  for_each = local.ssh_rules

  security_group_id = each.value.sg
  cidr_ipv4         = each.value.cidr
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
}

resource "aws_vpc_security_group_egress_rule" "all" {
  for_each = local.all_sgs

  security_group_id = each.value
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

# Your own machine(s): reach port 80 of the front door (nginx in fixed mode, a public ALB in autoscaling mode).
resource "aws_vpc_security_group_ingress_rule" "nginx_from_client" {
  for_each = toset(var.client_cidr_blocks)

  security_group_id = aws_security_group.nginx.id
  cidr_ipv4         = each.value
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
}

resource "aws_vpc_security_group_ingress_rule" "alb_from_client" {
  for_each = toset(var.client_cidr_blocks)

  security_group_id = aws_security_group.alb.id
  cidr_ipv4         = each.value
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
}
