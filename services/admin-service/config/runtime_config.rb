module AdminService
  module RuntimeConfig
    DATABASE_KEYS = %w[DATABASE_HOST DATABASE_USER DATABASE_PASSWORD].freeze

    module_function

    def validate!(database_required: true, redis_required: true)
      DATABASE_KEYS.each { |key| required_env(key) } if database_required && !database_url
      redis_url if redis_required
    end

    def database_url
      configured_env(ENV['PRIMARY_DATABASE_URL'] ? 'PRIMARY_DATABASE_URL' : 'DATABASE_URL')
    end

    def redis_url
      configured_env('REDIS_URL') ||
        "redis://#{required_env('REDIS_HOST')}:#{ENV.fetch('REDIS_PORT', '6379')}/0"
    end

    def required_env(key)
      configured_env(key) || raise("#{key} must be set")
    end

    def configured_env(key)
      value = ENV[key]
      value unless value.nil? || value.strip.empty?
    end
  end
end
