
# Application Load Balancer
resource "aws_lb" "hof_alb" {
  name               = "${var.name_prefix}-alb"
  load_balancer_type = "application"
  security_groups    = [var.security_group_id]
  subnets            = var.subnet_ids
}


# Target Group for the Application Load Balancer
resource "aws_lb_target_group" "hof_target_group" {
  name     = "${var.name_prefix}-target-group"
  port     = 8000
  protocol = "HTTP"
  vpc_id   = var.vpc_id

  # Health check configuration for the target group
  health_check {
    path     = "/openapi.json"
    matcher  = "200"
    interval = 10
  }
}


# Application Load Balancer Listener
resource "aws_lb_listener" "hof_listener" {
  load_balancer_arn = aws_lb.hof_alb.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.hof_target_group.arn
  }
}
