package com.otterworks.analytics.repository

import com.otterworks.analytics.model.*
import spray.json.*
import spray.json.DefaultJsonProtocol.*

import java.net.{URI, URLEncoder}
import java.net.http.{HttpClient, HttpRequest, HttpResponse}
import java.nio.charset.StandardCharsets.UTF_8
import java.time.{Duration, Instant}
import scala.concurrent.{ExecutionContext, Future}
import scala.jdk.FutureConverters.*
import scala.util.Using

final class ClickHouseMetricsRepository(
    writer: MetricsRepository,
    select: (String, Map[String, String]) => Future[String]
)(using ExecutionContext) extends MetricsRepository:
  import ClickHouseMetricsRepository.*

  private def rows(name: String, params: (String, String)*): Future[Vector[JsObject]] =
    select(query(name), params.toMap).map(_.linesIterator.filter(_.nonEmpty).map(_.parseJson.asJsObject).toVector)

  private def events(name: String, params: (String, String)*): Future[Vector[AnalyticsEvent]] =
    rows(name, params*).map(_.map { row =>
      AnalyticsEvent(
        string(row, "event_id"),
        string(row, "event_type"),
        string(row, "user_id"),
        string(row, "resource_id"),
        string(row, "resource_type"),
        row.fields.get("metadata").collect {
          case JsString(value) if value.nonEmpty => value.parseJson.convertTo[Map[String, String]]
        }.getOrElse(Map.empty),
        instant(string(row, "occurred_at"))
      )
    })

  def storeEvent(event: AnalyticsEvent): Future[Unit] = writer.storeEvent(event)

  def getDashboardSummary(period: String): Future[DashboardSummary] =
    rows("dashboard-summary", "cutoff" -> MetricsAggregator.periodToCutoff(period).toString).map { results =>
      val row = results.head
      DashboardSummary(period, number(row, "active_users"), number(row, "documents_created"),
        number(row, "files_uploaded"), number(row, "storage_used"), number(row, "collab_sessions"),
        number(row, "total_events"))
    }

  def getUserActivity(userId: String): Future[UserActivity] =
    events("user-activity", "user_id" -> userId).map(MetricsAggregator.userActivity(_, userId))

  def getDocumentStats(documentId: String): Future[DocumentStats] =
    events("document-stats", "document_id" -> documentId).map(MetricsAggregator.documentStats(_, documentId))

  def getTopContent(contentType: String, period: String, limit: Int): Future[TopContentResponse] =
    val cutoff = MetricsAggregator.periodToCutoff(period)
    events("top-content", "cutoff" -> cutoff.toString)
      .map(MetricsAggregator.topContent(_, contentType, period, limit, cutoff))

  def getActiveUsers(period: String): Future[ActiveUsersResponse] =
    rows("active-users", "cutoff" -> MetricsAggregator.periodToCutoff(period).toString).map { results =>
      val users = results.map(row =>
        ActiveUser(string(row, "user_id"), number(row, "event_count"), instant(number(row, "last_activity").toString).toString)
      ).toList
      ActiveUsersResponse(period, users.size.toLong, users)
    }

  def getStorageUsage(userId: Option[String]): Future[StorageUsageResponse] =
    events("storage-usage", "all_users" -> (if userId.isEmpty then "1" else "0"), "user_id" -> userId.getOrElse(""))
      .map(MetricsAggregator.storageUsage(_, userId))

  def getExportData(period: String): Future[List[Map[String, String]]] =
    rows("export-data", "cutoff" -> MetricsAggregator.periodToCutoff(period).toString).map(_.map { row =>
      val keys = List("event_id", "event_type", "user_id", "resource_id", "resource_type")
      keys.map(key => key -> string(row, key)).toMap + ("timestamp" -> instant(string(row, "occurred_at")).toString)
    }.toList)

  def getEventCount: Future[Long] =
    rows("event-count").map(results => number(results.head, "event_count"))

object ClickHouseMetricsRepository:
  private def string(row: JsObject, key: String): String = row.fields(key).convertTo[String]

  private def number(row: JsObject, key: String): Long = row.fields(key) match
    case JsString(value) => value.toLong
    case value => value.convertTo[Long]

  private def instant(nanos: String): Instant =
    val n = nanos.toLong
    Instant.ofEpochSecond(n / 1000000000L, n % 1000000000L)

  private def query(name: String): String =
    Using.resource(scala.io.Source.fromResource(s"clickhouse/$name.sql"))(_.mkString)

  def overHttp(writer: MetricsRepository, endpoint: URI, user: String, password: String)
      (using ExecutionContext): ClickHouseMetricsRepository =
    require(Set("http", "https").contains(endpoint.getScheme) && endpoint.getHost != null &&
      endpoint.getRawUserInfo == null && endpoint.getRawQuery == null && endpoint.getRawFragment == null,
      "ClickHouse endpoint must be an HTTP(S) URL without credentials, query or fragment")
    val client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build()
    new ClickHouseMetricsRepository(writer, (sql, params) =>
      def escape(value: String): String =
        URLEncoder.encode(value.replace("\\", "\\\\"), UTF_8)
      val bindings = params.toList.map { case (name, value) => s"param_$name=${escape(value)}" }
      val queryString = (List("readonly=1", "default_format=JSONEachRow") ++ bindings).mkString("&")
      val req = HttpRequest.newBuilder(URI.create(s"${endpoint.toASCIIString}?$queryString"))
        .timeout(Duration.ofMinutes(2))
        .header("X-ClickHouse-User", user)
        .header("X-ClickHouse-Key", password)
        .POST(HttpRequest.BodyPublishers.ofString(sql))
        .build()
      client.sendAsync(req, HttpResponse.BodyHandlers.ofString()).asScala.map { response =>
        if response.statusCode() != 200 then
          throw new IllegalStateException(s"ClickHouse query failed (HTTP ${response.statusCode()})")
        response.body()
      }
    )
