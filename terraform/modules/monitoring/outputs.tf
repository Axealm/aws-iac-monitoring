output "sns_topic_arn" {
  description = "アラートの通知先の SNS トピックの ARN"
  value       = aws_sns_topic.alerts.arn
}

output "alarm_names" {
  description = "作成した CloudWatch アラームの名前"
  value = concat(
    [for a in aws_cloudwatch_metric_alarm.status_check : a.alarm_name],
    [for a in aws_cloudwatch_metric_alarm.cpu_high : a.alarm_name],
    [aws_cloudwatch_metric_alarm.zabbix_heartbeat.alarm_name],
  )
}

output "heartbeat_namespace" {
  description = "Zabbix のハートビートを送る CloudWatch の名前空間"
  value       = local.heartbeat_namespace
}

output "heartbeat_metric_name" {
  description = "Zabbix のハートビートのメトリクス名"
  value       = local.heartbeat_metric_name
}

output "heartbeat_alarm_name" {
  description = "Zabbix のハートビートが途絶えたときのアラームの名前"
  value       = aws_cloudwatch_metric_alarm.zabbix_heartbeat.alarm_name
}
