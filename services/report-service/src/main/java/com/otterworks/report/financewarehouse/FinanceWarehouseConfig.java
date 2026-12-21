package com.otterworks.report.financewarehouse;

import com.fasterxml.jackson.databind.JsonNode;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.web.client.RestTemplateBuilder;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.PropertySource;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestTemplate;

import java.time.Duration;

@Configuration
@PropertySource("classpath:com/otterworks/report/financewarehouse/lakehouse.properties")
@ConditionalOnProperty(name = "finance.warehouse.enabled", havingValue = "true", matchIfMissing = true)
public class FinanceWarehouseConfig {
    @Bean
    public FinanceWarehouse financeWarehouse(@Value("${finance.warehouse.url}") String url) {
        RestTemplate client = new RestTemplateBuilder().setConnectTimeout(Duration.ofSeconds(5))
                .setReadTimeout(Duration.ofSeconds(60)).build();
        String base = url.replaceAll("/+$", "");
        return new LakehouseFinanceWarehouse((query, period) -> {
            try {
                return client.getForObject(base + "/queries/{query}?period={period}", JsonNode.class, query, period);
            } catch (RestClientException ex) {
                throw new DataAccessResourceFailureException("finance warehouse unavailable", ex);
            }
        });
    }
}
