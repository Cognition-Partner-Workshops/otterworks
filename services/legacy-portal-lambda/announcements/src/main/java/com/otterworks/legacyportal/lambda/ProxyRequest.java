package com.otterworks.legacyportal.lambda;

import com.fasterxml.jackson.databind.JsonNode;
import java.net.URLDecoder;
import java.nio.charset.Charset;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.Locale;

record ProxyRequest(JsonNode event) {
    String method() {
        return event.path("requestContext").path("http").path("method").asText(event.path("httpMethod").asText());
    }

    String path() {
        return event.path("rawPath").asText(event.path("path").asText("/"));
    }

    String query(String name) {
        if (event.has("rawQueryString")) {
            for (String pair : event.path("rawQueryString").asText().split("&")) {
                String[] parts = pair.split("=", 2);
                if (URLDecoder.decode(parts[0], StandardCharsets.UTF_8).equals(name)) {
                    return parts.length == 2 ? URLDecoder.decode(parts[1], StandardCharsets.UTF_8) : "";
                }
            }
            return "";
        }
        JsonNode repeated = event.path("multiValueQueryStringParameters").path(name);
        if (repeated.isArray() && !repeated.isEmpty()) return repeated.get(0).asText();
        return event.path("queryStringParameters").path(name).asText("");
    }

    String header(String name) {
        var headers = event.path("headers").fields();
        while (headers.hasNext()) {
            var header = headers.next();
            if (header.getKey().equalsIgnoreCase(name)) return header.getValue().asText("");
        }
        return "";
    }

    boolean jsonContentType() {
        String media = header("Content-Type").split(";", 2)[0].strip().toLowerCase(Locale.ROOT);
        return media.equals("application/json") || (media.startsWith("application/") && media.endsWith("+json"));
    }

    boolean acceptsJson() {
        String accept = header("Accept");
        if (accept.isBlank()) return true;
        int best = -1;
        double quality = 0;
        for (String item : accept.split(",")) {
            String[] parts = item.strip().toLowerCase(Locale.ROOT).split(";");
            int specificity = switch (parts[0].strip()) {
                case "application/json" -> 2;
                case "application/*" -> 1;
                case "*/*" -> 0;
                default -> -1;
            };
            if (specificity < 0 || specificity < best) continue;
            double value = 1;
            for (int i = 1; i < parts.length; i++) {
                String parameter = parts[i];
                if (parameter.strip().startsWith("q=")) {
                    try {
                        value = Double.parseDouble(parameter.strip().substring(2));
                    } catch (NumberFormatException e) {
                        value = 0;
                    }
                    break;
                }
            }
            quality = specificity > best ? value : Math.max(quality, value);
            best = specificity;
        }
        return quality > 0;
    }

    String body() {
        String body = event.path("body").asText("");
        if (!event.path("isBase64Encoded").asBoolean()) return body;
        Charset encoding = StandardCharsets.UTF_8;
        for (String parameter : header("Content-Type").split(";")) {
            String[] pair = parameter.strip().split("=", 2);
            if (pair.length == 2 && pair[0].strip().equalsIgnoreCase("charset")) {
                encoding = Charset.forName(pair[1].strip().replace("\"", ""));
            }
        }
        return new String(Base64.getDecoder().decode(body), encoding);
    }
}
