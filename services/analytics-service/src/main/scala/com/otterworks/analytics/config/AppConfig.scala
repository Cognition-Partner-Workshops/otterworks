package com.otterworks.analytics.config

import com.typesafe.config.{Config, ConfigFactory}

/** Typed configuration wrapper for the analytics service. */
final case class AppConfig(
    s3: S3Config,
    sqs: SqsConfig,
    aws: AwsConfig,
    postgres: Option[PostgresConfig],
    repository: RepositoryConfig,
    server: ServerConfig
)

final case class S3Config(dataLakeBucket: String)
final case class SqsConfig(eventsQueueUrl: Option[String])
final case class AwsConfig(region: String, endpointUrl: Option[String])
final case class PostgresConfig(
    url: String,
    user: String,
    password: String,
    maxPoolSize: Int
)

/** Selects the metrics store backend: "postgres" (durable, golden default) or "in-memory". */
final case class RepositoryConfig(backend: String):
  def isPostgres: Boolean = backend.trim.toLowerCase == "postgres"

final case class ServerConfig(host: String, port: Int)

object AppConfig:
  def load(): AppConfig =
    val config = ConfigFactory.load()
    fromConfig(config)

  def fromConfig(config: Config): AppConfig =
    val analytics = config.getConfig("analytics")

    val s3 = S3Config(
      dataLakeBucket = analytics.getString("s3.data-lake-bucket")
    )

    val sqs = SqsConfig(
      eventsQueueUrl = stringSetting(analytics, "sqs.events-queue-url").map(_.trim).filter(_.nonEmpty)
    )

    val aws = AwsConfig(
      region = analytics.getString("aws.region"),
      endpointUrl =
        if analytics.hasPath("aws.endpoint-url") then Some(analytics.getString("aws.endpoint-url"))
        else None
    )

    val repository = RepositoryConfig(
      backend =
        if analytics.hasPath("repository.backend") then analytics.getString("repository.backend")
        else "postgres"
    )

    val postgres =
      Option.when(repository.isPostgres)(postgresConfig(analytics.getConfig("postgres")))

    val server = ServerConfig(
      host = if analytics.hasPath("server.host") then analytics.getString("server.host") else "0.0.0.0",
      port = if analytics.hasPath("server.port") then analytics.getInt("server.port") else 8088
    )

    AppConfig(s3, sqs, aws, postgres, repository, server)

  private def stringSetting(config: Config, path: String): Option[String] =
    Option.when(config.hasPath(path))(config.getString(path))

  private def required(value: Option[String], key: String): String =
    value.filter(_.trim.nonEmpty).getOrElse(throw new IllegalArgumentException(s"$key must be set"))

  private def postgresConfig(pg: Config): PostgresConfig =
    val configuredUrl = stringSetting(pg, "url")
    val url = configuredUrl match
      case Some(value) => required(Some(value), "DATABASE_URL").trim
      case None =>
        val host = stringSetting(pg, "host")
        val address = required(host, if host.isDefined then "POSTGRES_HOST" else "DATABASE_URL").trim
        s"jdbc:postgresql://$address:${pg.getInt("port")}/${pg.getString("database")}"

    def credential(path: String, databaseKey: String, composeKey: String): String =
      val primary = stringSetting(pg, path)
      val compose = stringSetting(pg, s"compose-$path")
      val key = if primary.isDefined || (configuredUrl.isDefined && compose.isEmpty) then databaseKey else composeKey
      required(primary.orElse(compose), key)

    PostgresConfig(
      url = url,
      user = credential("user", "DATABASE_USER", "POSTGRES_USER").trim,
      password = credential("password", "DATABASE_PASSWORD", "POSTGRES_PASSWORD"),
      maxPoolSize = pg.getInt("max-pool-size")
    )
