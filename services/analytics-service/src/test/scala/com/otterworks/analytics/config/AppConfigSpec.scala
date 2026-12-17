package com.otterworks.analytics.config

import com.typesafe.config.{ConfigFactory, ConfigValueFactory}
import org.scalatest.flatspec.AnyFlatSpec
import org.scalatest.matchers.should.Matchers

class AppConfigSpec extends AnyFlatSpec with Matchers:
  private val config = ConfigFactory.parseString("""
    analytics {
      repository.backend = postgres
      s3.data-lake-bucket = test-data-lake
      aws.region = us-east-1
      postgres {
        url = "jdbc:postgresql://database:5432/analytics"
        user = analytics
        password = test-password
        port = 5432
        database = analytics
        max-pool-size = 10
      }
    }
  """)

  behavior of "AppConfig"

  for (path, key) <- Seq(
      "url" -> "DATABASE_URL",
      "user" -> "DATABASE_USER",
      "password" -> "DATABASE_PASSWORD"
    )
  do
    it should s"reject missing and blank $key for the PostgreSQL backend" in {
      val setting = s"analytics.postgres.$path"
      val invalid = Seq(
        config.withoutPath(setting),
        config.withValue(setting, ConfigValueFactory.fromAnyRef("")),
        config.withValue(setting, ConfigValueFactory.fromAnyRef("   "))
      )
      invalid.foreach { input =>
        intercept[IllegalArgumentException](AppConfig.fromConfig(input)).getMessage shouldBe s"$key must be set"
      }
    }

  it should "use a configured Compose host and credentials without a DATABASE_URL" in {
    val compose = ConfigFactory.parseString("""
      analytics.postgres {
        host = compose-db
        compose-user = compose-user
        compose-password = compose-password
      }
    """).withFallback(
      config.withoutPath("analytics.postgres.url")
        .withoutPath("analytics.postgres.user")
        .withoutPath("analytics.postgres.password")
    )
    AppConfig.fromConfig(compose).postgres shouldBe Some(
      PostgresConfig("jdbc:postgresql://compose-db:5432/analytics", "compose-user", "compose-password", 10)
    )

    val blankHost = compose.withValue("analytics.postgres.host", ConfigValueFactory.fromAnyRef("   "))
    intercept[IllegalArgumentException](AppConfig.fromConfig(blankHost)).getMessage shouldBe "POSTGRES_HOST must be set"
  }

  it should "not require database or queue settings in explicit in-memory mode" in {
    val inMemory = config.withoutPath("analytics.postgres")
      .withValue("analytics.repository.backend", ConfigValueFactory.fromAnyRef("in-memory"))
    val settings = AppConfig.fromConfig(inMemory)
    settings.postgres shouldBe None
    settings.sqs.eventsQueueUrl shouldBe None
  }
