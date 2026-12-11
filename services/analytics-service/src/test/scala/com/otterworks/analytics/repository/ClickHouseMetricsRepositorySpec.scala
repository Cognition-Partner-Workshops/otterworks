package com.otterworks.analytics.repository

import com.otterworks.analytics.config.PostgresConfig
import com.otterworks.analytics.model.*
import org.scalatest.concurrent.ScalaFutures
import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers

import java.time.Instant
import scala.concurrent.{ExecutionContext, Future}

class ClickHouseMetricsRepositorySpec extends AnyFlatSpec with Matchers with ScalaFutures:
  given ExecutionContext = ExecutionContext.global

  "ClickHouseMetricsRepository" should "bind query parameters and keep event writes in PostgreSQL's writer" in {
    val writer = new InMemoryMetricsRepository(PostgresConfig("", "", "", 1))
    val time = Instant.now().minusSeconds(60).plusNanos(123)
    val nanos = time.getEpochSecond * 1000000000L + time.getNano
    val event = AnalyticsEvent("event", EventType.DocumentViewed, "user", "doc", "document", Map("title" -> "Example"), time)
    val eventRow = raw"""{"event_id":"event","event_type":"document.viewed","user_id":"user","resource_id":"doc","resource_type":"document","metadata":"{\"title\":\"Example\"}","occurred_at":"$nanos"}"""
    val repository = new ClickHouseMetricsRepository(writer, (sql, params) =>
      Future.successful(
        if sql.contains("{document_id:String}") then
          params shouldBe Map("document_id" -> "doc")
          eventRow
        else if sql.contains("{all_users:UInt8}") then
          params shouldBe Map("all_users" -> "1", "user_id" -> "")
          ""
        else if sql.contains("{user_id:String}") then
          params shouldBe Map("user_id" -> "user")
          eventRow
        else if sql.contains("AS active_users") then
          Instant.parse(params("cutoff")).isBefore(time) shouldBe true
          """{"active_users":"1","documents_created":"0","files_uploaded":"0","storage_used":"0","collab_sessions":"0","total_events":"1"}"""
        else if sql.contains("AS last_activity") then
          s"""{"user_id":"user","event_count":"1","last_activity":"$nanos"}"""
        else if sql.contains("{cutoff:String}") then
          Instant.parse(params("cutoff")).isBefore(time) shouldBe true
          eventRow
        else
          params shouldBe empty
          """{"event_count":"1"}"""
      )
    )

    repository.storeEvent(event).futureValue
    writer.getEventCount.futureValue shouldBe 1L
    repository.getDashboardSummary("7d").futureValue shouldBe writer.getDashboardSummary("7d").futureValue
    repository.getUserActivity("user").futureValue shouldBe writer.getUserActivity("user").futureValue
    repository.getDocumentStats("doc").futureValue shouldBe writer.getDocumentStats("doc").futureValue
    repository.getTopContent("documents", "7d", 10).futureValue shouldBe writer.getTopContent("documents", "7d", 10).futureValue
    repository.getActiveUsers("7d").futureValue shouldBe writer.getActiveUsers("7d").futureValue
    repository.getStorageUsage(None).futureValue shouldBe writer.getStorageUsage(None).futureValue
    repository.getExportData("7d").futureValue shouldBe writer.getExportData("7d").futureValue
    repository.getEventCount.futureValue shouldBe 1L
  }
