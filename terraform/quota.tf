# Stops `terraform plan` before AWS rejects the launch with VcpuLimitExceeded.
locals {
  vcpus_by_size = {
    large      = 2
    xlarge     = 4
    "2xlarge"  = 8
    "4xlarge"  = 16
    "8xlarge"  = 32
    "12xlarge" = 48
    "16xlarge" = 64
  }

  vcpu_of = {
    for t in distinct([
      var.app_instance_type,
      var.nginx_instance_type,
      var.redis_instance_type,
      var.mongo_instance_type,
      var.locust_instance_type,
    ]) : t => lookup(local.vcpus_by_size, element(split(".", t), 1), 0)
  }

  app_instances_peak = var.enable_autoscaling ? var.asg_max_size : var.app_instance_count

  vcpu_peak = (
    local.app_instances_peak * local.vcpu_of[var.app_instance_type]
    + (var.enable_autoscaling ? 0 : local.vcpu_of[var.nginx_instance_type])
    + local.vcpu_of[var.redis_instance_type]
    + local.vcpu_of[var.mongo_instance_type]
    + var.locust_instance_count * local.vcpu_of[var.locust_instance_type]
  )
}

resource "terraform_data" "vcpu_quota_guard" {
  lifecycle {
    precondition {
      condition     = var.vcpu_quota == 0 || local.vcpu_peak <= var.vcpu_quota
      error_message = "Peak vCPU use would be ${local.vcpu_peak}, above vcpu_quota = ${var.vcpu_quota}. Reduce app_instance_count / asg_max_size or use smaller instance types (or raise vcpu_quota after requesting a quota increase)."
    }
  }
}
