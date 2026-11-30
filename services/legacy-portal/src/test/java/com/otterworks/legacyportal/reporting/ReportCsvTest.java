package com.otterworks.legacyportal.reporting;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class ReportCsvTest {
    @Test
    void escapesDelimitersAndSpreadsheetFormulasWithoutChangingMoney() {
        ReportDefinition report = new ReportDefinition("detail", "Detail", "Return detail",
                List.of(new ReportColumn("account", "Account", ReportColumn.Type.TEXT),
                        new ReportColumn("amount", "Amount (USD)", ReportColumn.Type.MONEY)),
                List.of(), false, "select 1");
        String output = new ReportCsv().encode(report, List.of(
                Map.of("account", "North, \"A-1\"", "amount", 145L),
                Map.of("account", " =RETURN()", "amount", -321L),
                Map.of("account", "Line 1\nLine 2", "amount", 0L)));
        assertThat(output).isEqualTo("Account,Amount (USD)\r\n"
                + "\"North, \"\"A-1\"\"\",1.45\r\n"
                + "' =RETURN(),-3.21\r\n"
                + "\"Line 1\nLine 2\",0.00\r\n");
    }
}
