package com.otterworks.auth;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.core.env.Environment;
import org.springframework.util.StringUtils;

@SpringBootApplication
public class AuthServiceApplication {

  public static void main(String[] args) {
    SpringApplication application = new SpringApplication(AuthServiceApplication.class);
    application.addInitializers(context -> requireDatasourceUrl(context.getEnvironment()));
    application.run(args);
  }

  static void requireDatasourceUrl(Environment environment) {
    if (!StringUtils.hasText(environment.getProperty("spring.datasource.url"))) {
      throw new IllegalStateException("SPRING_DATASOURCE_URL must be set");
    }
  }
}
