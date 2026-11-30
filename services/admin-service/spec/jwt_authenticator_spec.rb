require 'rails_helper'

RSpec.describe JwtAuthenticator do
  let(:app) { ->(env) { [200, { 'content-type' => 'text/plain' }, [env.fetch('jwt.user_id')]] } }
  let(:request) { Rack::MockRequest.new(described_class.new(app)) }
  let(:path) { '/api/v1/admin/announcements' }

  before do
    allow(Rails.application.credentials).to receive(:jwt_secret).and_return(nil)
    allow(ENV).to receive(:fetch).and_call_original
  end

  it 'authenticates with the environment-specific secret when JWT_SECRET is not set' do
    secret = Rails.configuration.x.jwt_secret
    allow(ENV).to receive(:fetch).with('JWT_SECRET', secret).and_return(secret)

    response = request.get(path, 'HTTP_AUTHORIZATION' => auth_headers(user_id: 'admin').fetch('Authorization'))

    expect(response.status).to eq(200)
    expect(response.body).to eq('admin')
  end

  it 'prefers JWT_SECRET over the environment-specific secret' do
    secret = SecureRandom.hex(32)
    allow(ENV).to receive(:fetch).with('JWT_SECRET', Rails.configuration.x.jwt_secret).and_return(secret)
    token = JWT.encode({ sub: 'admin' }, secret, 'HS256')

    response = request.get(path, 'HTTP_AUTHORIZATION' => "Bearer #{token}")

    expect(response.status).to eq(200)
    expect(response.body).to eq('admin')
  end
end
