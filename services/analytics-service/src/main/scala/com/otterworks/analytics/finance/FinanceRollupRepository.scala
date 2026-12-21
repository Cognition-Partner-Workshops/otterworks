package com.otterworks.analytics.finance

import com.typesafe.config.Config
import java.net.{URI, URLEncoder}
import java.nio.charset.StandardCharsets
import scala.concurrent.{ExecutionContext, Future, blocking}
import scala.io.Source
import spray.json.*
import spray.json.DefaultJsonProtocol.*

case class FinanceRollup(month: String, region: String, plan: String,
                         billedRevenue: BigDecimal, collectedCash: BigDecimal, activeAccounts: Long)

trait FinanceRollupRepository:
  def rollups(status: String, plan: String): Future[List[FinanceRollup]]

case class FinanceSettings(enabled: Boolean, statuses: List[String], featuredPlan: String,
                           url: String)

object FinanceSettings:
  def load(config: Config): FinanceSettings =
    import scala.jdk.CollectionConverters.*
    val c = config.getConfig("finance.warehouse")
    FinanceSettings(c.getBoolean("enabled"), c.getStringList("statuses").asScala.toList,
      c.getString("featured-plan"), c.getString("url"))

object LakehouseFinanceRollupRepository:
  private def get(url: String): String =
    val connection = URI.create(url).toURL.openConnection()
    connection.setConnectTimeout(5000)
    connection.setReadTimeout(60000)
    val source = Source.fromInputStream(connection.getInputStream, "UTF-8")
    try source.mkString
    finally source.close()

class LakehouseFinanceRollupRepository(settings: FinanceSettings,
    get: String => String = LakehouseFinanceRollupRepository.get)(using ec: ExecutionContext)
    extends FinanceRollupRepository:
  override def rollups(status: String, plan: String): Future[List[FinanceRollup]] = Future {
    blocking {
      def encode(value: String) = URLEncoder.encode(value, StandardCharsets.UTF_8.name())
      val url = s"${settings.url.stripSuffix("/")}/queries/analytics?status=${encode(status)}&plan=${encode(plan)}"
      get(url).parseJson.convertTo[List[Map[String, JsValue]]].map { fields =>
        def row(column: String): String = fields(column) match
          case JsNull => null
          case value => value.convertTo[String]
        FinanceRollup(row("MONTH_LABEL"), row("REGION_CD"), row("PLAN_NAME"),
          BigDecimal(row("BILLED_REVENUE")), BigDecimal(row("COLLECTED_CASH")), row("ACTIVE_ACCOUNTS").toLong)
      }
    }
  }

class CachedFinanceRollups(delegate: FinanceRollupRepository, ttlNanos: Long = 900000000000L,
                          now: () => Long = () => System.nanoTime())(using ec: ExecutionContext)
    extends FinanceRollupRepository:
  private var cache = Map.empty[(String, String), (Long, List[FinanceRollup])]
  override def rollups(status: String, plan: String): Future[List[FinanceRollup]] = synchronized {
    val key = (status, plan)
    cache.get(key).filter(entry => now() - entry._1 < ttlNanos) match
      case Some((_, rows)) => Future.successful(rows)
      case None => delegate.rollups(status, plan).map { rows =>
        synchronized { cache = cache.filter(entry => now() - entry._2._1 < ttlNanos) + (key -> (now(), rows)) }
        rows
      }
  }
