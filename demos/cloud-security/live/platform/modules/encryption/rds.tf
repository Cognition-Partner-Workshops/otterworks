resource "aws_db_subnet_group" "reconciliation" {
  name       = "${var.name}-database-subnets"
  subnet_ids = var.database_subnet_ids
}

resource "aws_db_parameter_group" "reconciliation" {
  name   = "${var.name}-postgres"
  family = "postgres16"

  parameter {
    name  = "rds.force_ssl"
    value = var.database_force_ssl ? "1" : "0"
  }
}

resource "aws_db_instance" "reconciliation" {
  identifier                = "${var.name}-db"
  engine                    = "postgres"
  engine_version            = "16"
  instance_class            = "db.t4g.micro"
  allocated_storage         = 20
  db_name                   = "reconciliation"
  username                  = "reconciliation_admin"
  password                  = var.database_password
  publicly_accessible       = var.database_is_public
  storage_encrypted         = true
  kms_key_id                = aws_kms_key.volume["ledger"].arn
  db_subnet_group_name      = aws_db_subnet_group.reconciliation.name
  vpc_security_group_ids    = [var.database_security_group_id]
  parameter_group_name      = aws_db_parameter_group.reconciliation.name
  backup_retention_period   = 7
  skip_final_snapshot       = false
  final_snapshot_identifier = "${var.name}-db-final"
  copy_tags_to_snapshot     = true
}
