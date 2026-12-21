require 'json'
require 'net/http'

module FinanceWarehouse
  class LakehouseClient
    class Unavailable < StandardError; end

    def initialize(url: nil, get: nil)
      @url = url || Rails.application.config_for(:finance_warehouse).fetch(:url)
      @get = get || method(:get_response)
    end

    def query(name)
      response = @get.call(URI("#{@url.chomp('/')}/queries/#{name}"))
      raise Unavailable unless response.is_a?(Net::HTTPSuccess)

      JSON.parse(response.body)
    rescue StandardError
      raise Unavailable, 'finance warehouse unavailable'
    end

    private

    def get_response(uri)
      Net::HTTP.start(uri.host, uri.port, use_ssl: uri.scheme == 'https', open_timeout: 5, read_timeout: 60) do |http|
        http.get(uri.request_uri)
      end
    end
  end
end
