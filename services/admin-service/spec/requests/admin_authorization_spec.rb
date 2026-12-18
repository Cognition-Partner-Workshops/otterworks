require 'rails_helper'

RSpec.describe 'Admin API authorization', type: :request do
  let(:target) { create(:admin_user) }

  def token_headers(claims)
    payload = { sub: SecureRandom.uuid, email: 'caller@otterworks.com',
                exp: 1.hour.from_now.to_i, iat: Time.current.to_i }.merge(claims)
    { 'Authorization' => "Bearer #{JWT.encode(payload, Rails.application.secrets.jwt_secret, 'HS256')}" }
  end

  context 'with a token whose roles are only USER' do
    let(:headers) { token_headers(roles: ['USER']) }

    it 'returns 403 on GET /api/v1/admin/users' do
      get '/api/v1/admin/users', headers: headers
      expect(response).to have_http_status(:forbidden)
    end

    it 'returns 403 on PUT /api/v1/admin/users/:id and leaves the user unchanged' do
      put "/api/v1/admin/users/#{target.id}", params: { user: { role: 'super_admin' } }, headers: headers
      expect(response).to have_http_status(:forbidden)
      expect(target.reload.role).not_to eq('super_admin')
    end

    it 'returns 403 on PUT /api/v1/admin/users/:id/suspend' do
      put "/api/v1/admin/users/#{target.id}/suspend", headers: headers
      expect(response).to have_http_status(:forbidden)
      expect(target.reload.status).not_to eq('suspended')
    end

    it 'returns 403 on POST /api/v1/admin/bulk/users' do
      post '/api/v1/admin/bulk/users',
           params: { operation: 'suspend', user_ids: [target.id] }, headers: headers
      expect(response).to have_http_status(:forbidden)
    end
  end

  it 'returns 403 when the token has no roles claim' do
    get '/api/v1/admin/users', headers: token_headers({})
    expect(response).to have_http_status(:forbidden)
  end

  it 'ignores a self-declared legacy role claim' do
    get '/api/v1/admin/users', headers: token_headers(role: 'super_admin', roles: ['USER'])
    expect(response).to have_http_status(:forbidden)
  end

  it 'returns 403 when roles is a string rather than a list' do
    get '/api/v1/admin/users', headers: token_headers(roles: 'ADMIN')
    expect(response).to have_http_status(:forbidden)
  end

  context 'with a token whose roles include ADMIN' do
    let(:headers) { token_headers(roles: %w[ADMIN USER]) }

    it 'returns 200 on GET /api/v1/admin/users' do
      get '/api/v1/admin/users', headers: headers
      expect(response).to have_http_status(:ok)
    end

    it 'returns 200 on PUT /api/v1/admin/users/:id' do
      put "/api/v1/admin/users/#{target.id}", params: { user: { display_name: 'Renamed' } }, headers: headers
      expect(response).to have_http_status(:ok)
    end

    it 'allows a supported role change without mass-assigning status' do
      put "/api/v1/admin/users/#{target.id}", params: { user: { role: 'editor', status: 'suspended' } }, headers: headers
      expect(response).to have_http_status(:ok)
      expect(target.reload).to have_attributes(role: 'editor', status: 'active')
    end

    it 'rejects an unsupported role without changing the user' do
      put "/api/v1/admin/users/#{target.id}", params: { user: { role: 'ADMIN' } }, headers: headers
      expect(response).to have_http_status(:unprocessable_entity)
      expect(target.reload.role).to eq('viewer')
    end

    it 'also rejects an unsupported role in a bulk update' do
      post '/api/v1/admin/bulk/users',
           params: { operation: 'update_role', user_ids: [target.id], role: 'ADMIN' }, headers: headers
      expect(response).to have_http_status(:unprocessable_entity)
      expect(target.reload.role).to eq('viewer')
    end
  end

  it 'still returns 401 without a token' do
    get '/api/v1/admin/users'
    expect(response).to have_http_status(:unauthorized)
  end

  context 'with an alert webhook secret configured' do
    let(:webhook_secret) { 'test-alert-webhook-secret' }
    let(:path) { '/api/v1/admin/alerts/ingest' }

    before do
      allow(ENV).to receive(:fetch).and_call_original
      allow(ENV).to receive(:fetch).with('ALERT_WEBHOOK_SECRET', nil).and_return(webhook_secret)
    end

    it 'accepts X-Alert-Secret without a JWT' do
      post path, params: { alerts: [] }, headers: { 'X-Alert-Secret' => webhook_secret }, as: :json
      expect(response).to have_http_status(:ok)
    end

    it 'accepts the Grafana bearer secret without a JWT' do
      post path, params: { alerts: [] }, headers: { 'Authorization' => "Bearer #{webhook_secret}" }, as: :json
      expect(response).to have_http_status(:ok)
    end

    it 'returns 401 without the webhook secret' do
      post path, params: { alerts: [] }, as: :json
      expect(response).to have_http_status(:unauthorized)
    end

    it 'returns 401 for the wrong webhook secret' do
      post path, params: { alerts: [] }, headers: { 'X-Alert-Secret' => 'wrong' }, as: :json
      expect(response).to have_http_status(:unauthorized)
    end
  end

  context 'with a chaos secret configured' do
    let(:chaos_secret) { 'test-chaos-secret' }
    let(:path) { '/api/v1/admin/chaos' }
    let(:headers) { { 'X-Chaos-Secret' => chaos_secret } }
    let(:redis) { instance_double(Redis) }
    let(:key) { 'chaos:search-service:suggest_500' }
    let(:scenario) { { service: 'search-service', scenario: 'suggest_500' } }

    before do
      allow(ENV).to receive(:fetch).and_call_original
      allow(ENV).to receive(:fetch).with('CHAOS_SECRET', nil).and_return(chaos_secret)
      allow(Redis).to receive(:new).and_return(redis)
    end

    it 'triggers with X-Chaos-Secret without a JWT' do
      expect(redis).to receive(:setex).with(key, 600, '1')
      expect(ChaosProbeService).to receive(:start).with(service: 'search-service', redis_key: key)

      post path, params: scenario, headers: headers, as: :json
      expect(response).to have_http_status(:ok)
    end

    it 'resets with X-Chaos-Secret without a JWT' do
      expect(redis).to receive(:keys).with('chaos:*').and_return([key])
      expect(redis).to receive(:del).with(key)

      delete path, headers: headers
      expect(response).to have_http_status(:ok)
    end

    it 'returns 401 on trigger without the chaos secret' do
      post path, params: scenario, as: :json
      expect(response).to have_http_status(:unauthorized)
    end

    it 'returns 401 on reset with the wrong chaos secret' do
      delete path, headers: { 'X-Chaos-Secret' => 'wrong' }
      expect(response).to have_http_status(:unauthorized)
    end
  end

  it 'leaves /health open' do
    get '/health'
    expect(response).not_to have_http_status(:forbidden)
  end
end
