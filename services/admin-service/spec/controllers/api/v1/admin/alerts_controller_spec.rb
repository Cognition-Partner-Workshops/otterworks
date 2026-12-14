require 'rails_helper'

RSpec.describe Api::V1::Admin::AlertsController do
  let(:payload) do
    {
      status: 'firing',
      alerts: [
        {
          status: 'firing',
          labels: { alertname: 'HighErrorRate', severity: 'critical', affected_service: 'file-service' },
          annotations: { summary: 'file-service 5xx rate high', description: 'Error rate above 5%' }
        }
      ]
    }
  end

  def with_alert_secret(value)
    previous = ENV.fetch('ALERT_WEBHOOK_SECRET', nil)
    value.nil? ? ENV.delete('ALERT_WEBHOOK_SECRET') : ENV['ALERT_WEBHOOK_SECRET'] = value
    yield
  ensure
    previous.nil? ? ENV.delete('ALERT_WEBHOOK_SECRET') : ENV['ALERT_WEBHOOK_SECRET'] = previous
  end

  before do
    allow(AdminSettingsService).to receive(:auto_investigate_enabled?).and_return(false)
    allow(DevinSessionService).to receive(:create_session).and_return(nil)
  end

  describe 'POST #ingest' do
    context 'when ALERT_WEBHOOK_SECRET is unset in production' do
      before { allow(Rails).to receive(:env).and_return(ActiveSupport::StringInquirer.new('production')) }

      it 'returns 401 and creates no incident' do
        with_alert_secret(nil) do
          expect { post :ingest, params: payload, as: :json }.not_to change(Incident, :count)
        end
        expect(response).to have_http_status(:unauthorized)
      end

      it 'returns 401 when the secret is blank' do
        with_alert_secret('') do
          expect { post :ingest, params: payload, as: :json }.not_to change(Incident, :count)
        end
        expect(response).to have_http_status(:unauthorized)
      end

      it 'does not resolve open incidents' do
        incident = Incident.create!(title: 'real', description: 'real', severity: 'high', status: 'open',
                                    affected_service: 'file-service')
        resolved = { status: 'resolved', alerts: [payload[:alerts].first.merge(status: 'resolved')] }
        with_alert_secret(nil) { post :ingest, params: resolved, as: :json }
        expect(response).to have_http_status(:unauthorized)
        expect(incident.reload.status).to eq('open')
      end
    end

    context 'when ALERT_WEBHOOK_SECRET is set' do
      around { |example| with_alert_secret('s3cret-value') { example.run } }

      it 'rejects a request without the secret' do
        post :ingest, params: payload, as: :json
        expect(response).to have_http_status(:unauthorized)
      end

      it 'rejects a wrong secret' do
        request.headers['X-Alert-Secret'] = 'wrong'
        expect { post :ingest, params: payload, as: :json }.not_to change(Incident, :count)
        expect(response).to have_http_status(:unauthorized)
      end

      it 'accepts the X-Alert-Secret header' do
        request.headers['X-Alert-Secret'] = 's3cret-value'
        expect { post :ingest, params: payload, as: :json }.to change(Incident, :count).by(1)
        expect(response).to have_http_status(:ok)
      end

      it 'accepts the Grafana Bearer token' do
        request.headers['Authorization'] = 'Bearer s3cret-value'
        expect { post :ingest, params: payload, as: :json }.to change(Incident, :count).by(1)
        expect(response).to have_http_status(:ok)
      end
    end

    context 'when ALERT_WEBHOOK_SECRET is unset in test' do
      it 'accepts the request' do
        with_alert_secret(nil) { post :ingest, params: payload, as: :json }
        expect(response).to have_http_status(:ok)
      end
    end
  end
end
