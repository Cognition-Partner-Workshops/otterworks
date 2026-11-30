resource "aws_ebs_volume" "worker_cache" {
  availability_zone = var.cache_availability_zone
  size              = 8
  type              = "gp3"
  encrypted         = true
  kms_key_id        = aws_kms_key.volume["cache"].arn
  tags              = { Name = "${var.name}-worker-cache" }
}

resource "aws_volume_attachment" "worker_cache" {
  device_name = "/dev/sdf"
  instance_id = var.worker_instance_id
  volume_id   = aws_ebs_volume.worker_cache.id
}
