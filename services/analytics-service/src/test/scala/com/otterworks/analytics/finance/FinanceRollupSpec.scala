package com.otterworks.analytics.finance

import akka.http.scaladsl.model.StatusCodes
import akka.http.scaladsl.server.Route
import akka.http.scaladsl.testkit.ScalatestRouteTest
import com.typesafe.config.ConfigFactory
import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers
import java.io.IOException
import scala.concurrent.{Await, Future}
import scala.concurrent.duration.*
import spray.json.*

class FinanceRollupSpec extends AnyFlatSpec with Matchers with ScalatestRouteTest:
  private val settings = FinanceSettings.load(ConfigFactory.parseResources(
    "com/otterworks/analytics/finance/lakehouse.conf").resolve())
  private val row = FinanceRollup("2026-01", "California", "Workspace Team - Monthly", BigDecimal("18000.50"),
    BigDecimal("15000.25"), 14)

  "Finance lakehouse" should "encode filters and map rows including empty results" in {
    var urls = List.empty[String]
    val repo = new LakehouseFinanceRollupRepository(settings, url =>
      urls = urls :+ url
      if url.contains("status=Pending") then "[]"
      else """[{"MONTH_LABEL":"2026-01","REGION_CD":"California","PLAN_NAME":"Workspace Team - Monthly",
                "BILLED_REVENUE":"18000.50","COLLECTED_CASH":"15000.25","ACTIVE_ACCOUNTS":"14"}]"""
    )
    Await.result(repo.rollups(settings.statuses.head, "Team & Plus"), 3.seconds) shouldBe List(row)
    Await.result(repo.rollups("Pending", "PRO"), 3.seconds) shouldBe empty
    urls shouldBe List(s"${settings.url}/queries/analytics?status=Active&plan=Team+%26+Plus",
      s"${settings.url}/queries/analytics?status=Pending&plan=PRO")
  }

  it should "return connection failures through the future" in {
    val repo = new LakehouseFinanceRollupRepository(settings, _ => throw new IOException("unavailable"))
    intercept[IOException](Await.result(repo.rollups(settings.statuses.head, settings.featuredPlan), 3.seconds))
  }

  "Finance route" should "serve defaults and supplied filters" in {
    var filters = List.empty[(String, String)]
    val repo = new FinanceRollupRepository:
      def rollups(status: String, plan: String) =
        filters = filters :+ (status, plan)
        Future.successful(List(row))
    val routes = new FinanceRoutes(repo, settings).routes
    Get("/api/v1/analytics/finance/rollups") ~> routes ~> check {
      status shouldBe StatusCodes.OK
      responseAs[String].parseJson.asInstanceOf[JsArray].elements.size shouldBe 1
    }
    Get("/api/v1/analytics/finance/rollups?status=Pending&plan=PRO") ~> routes ~> check {
      status shouldBe StatusCodes.OK
    }
    filters shouldBe List((settings.statuses.head, settings.featuredPlan), ("Pending", "PRO"))
  }

  it should "serve empty results and reject invalid filters" in {
    val repo = new FinanceRollupRepository:
      def rollups(status: String, plan: String) = Future.successful(Nil)
    val routes = new FinanceRoutes(repo, settings).routes
    Get("/api/v1/analytics/finance/rollups") ~> routes ~> check {
      responseAs[String].parseJson shouldBe JsArray()
    }
    Get("/api/v1/analytics/finance/rollups?status=") ~> routes ~> check {
      status shouldBe StatusCodes.BadRequest
    }
    Get("/api/v1/analytics/finance/rollups") ~>
      Route.seal(new FinanceRoutes(repo, settings.copy(enabled = false)).routes) ~> check {
        status shouldBe StatusCodes.NotFound
      }
  }

  it should "sanitize warehouse failures" in {
    val repo = new FinanceRollupRepository:
      def rollups(status: String, plan: String) = Future.failed(new IOException("private details"))
    Get("/api/v1/analytics/finance/rollups") ~> new FinanceRoutes(repo, settings).routes ~> check {
      status shouldBe StatusCodes.ServiceUnavailable
      responseAs[String] shouldBe "finance warehouse unavailable"
    }
  }

  "Finance cache" should "reuse successful rows until expiry and isolate filters" in {
    var calls = 0
    var clock = 0L
    val delegate = new FinanceRollupRepository:
      def rollups(status: String, plan: String) =
        calls += 1
        Future.successful(List(row))
    val cache = new CachedFinanceRollups(delegate, 100L, () => clock)
    def load(status: String) = Await.result(cache.rollups(status, settings.featuredPlan), 3.seconds)
    load("Active")
    load("Active")
    calls shouldBe 1
    load("Pending")
    calls shouldBe 2
    clock = 101L
    load("Active")
    calls shouldBe 3
  }
