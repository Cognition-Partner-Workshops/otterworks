require 'spec_helper'
require_relative '../../config/runtime_config'

RSpec.describe AdminService::RuntimeConfig do
  let(:settings) do
    {
      'DATABASE_HOST' => 'postgres',
      'DATABASE_USER' => 'admin',
      'DATABASE_PASSWORD' => 'fixture',
      'REDIS_HOST' => 'redis'
    }
  end

  before do
    allow(ENV).to receive(:[]).and_call_original
    (settings.keys + %w[DATABASE_URL PRIMARY_DATABASE_URL REDIS_URL]).each do |key|
      allow(ENV).to receive(:[]).with(key) { settings[key] }
    end
    allow(ENV).to receive(:fetch).with('REDIS_PORT', '6379').and_return('6379')
  end

  %w[DATABASE_HOST DATABASE_USER DATABASE_PASSWORD REDIS_HOST].each do |key|
    [nil, '', " \t"].each do |value|
      it "rejects #{key} set to #{value.inspect} at startup" do
        settings[key] = value

        expect { described_class.validate! }.to raise_error("#{key} must be set")
      end
    end
  end

  it 'uses the configured Redis host' do
    expect(described_class.redis_url).to eq('redis://redis:6379/0')
  end

  it 'allows local database defaults without bypassing the Redis check' do
    settings.delete('DATABASE_HOST')
    settings.delete('DATABASE_USER')
    settings.delete('DATABASE_PASSWORD')

    expect { described_class.validate!(database_required: false) }.not_to raise_error

    settings.delete('REDIS_HOST')

    expect { described_class.validate!(database_required: false) }.to raise_error('REDIS_HOST must be set')
  end

  it 'accepts explicit URLs instead of the separate connection settings' do
    settings.replace(
      'DATABASE_URL' => 'postgresql://postgres/admin',
      'REDIS_URL' => 'rediss://redis:6380/2'
    )

    expect { described_class.validate! }.not_to raise_error
    expect(described_class.redis_url).to eq('rediss://redis:6380/2')
  end
end
