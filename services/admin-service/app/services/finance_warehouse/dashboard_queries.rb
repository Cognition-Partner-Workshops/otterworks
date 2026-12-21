require 'bigdecimal'

module FinanceWarehouse
  class DashboardQueries
    class Disabled < StandardError; end

    CACHE_KEY = 'finance_warehouse/dashboard'.freeze

    def self.enabled?
      ActiveModel::Type::Boolean.new.cast(Rails.application.config_for(:finance_warehouse).fetch(:enabled))
    end

    def initialize(client: LakehouseClient.new)
      @client = client
    end

    def dashboard
      check_enabled!
      Rails.cache.fetch(CACHE_KEY, expires_in: 1.hour) { call }
    end

    def refresh
      result = call
      Rails.cache.write(CACHE_KEY, result, expires_in: 1.hour)
      result
    end

    def call
      check_enabled!
      summary = @client.query('admin_summary').fetch(0)
      {
        dso: decimal(summary.fetch('DSO')),
        ar_open_balance: decimal(summary.fetch('AR_OPEN_BALANCE')),
        collections_30_days: decimal(summary.fetch('COLLECTIONS_30_DAYS')),
        top_overdue_accounts: @client.query('admin_overdue').map { |row| overdue_account(row) }
      }
    end

    private

    def check_enabled!
      raise Disabled, 'finance warehouse is disabled' unless self.class.enabled?
    end

    def decimal(value)
      BigDecimal(value.to_s).to_s('F')
    end

    def overdue_account(row)
      {
        account_no: row.fetch('ACCOUNT_NO').strip,
        customer_name: row.fetch('CUSTOMER_NAME'),
        oldest_due_date: row.fetch('OLDEST_DUE_DATE').to_s,
        overdue_balance: decimal(row.fetch('OVERDUE_BALANCE'))
      }
    end
  end
end
