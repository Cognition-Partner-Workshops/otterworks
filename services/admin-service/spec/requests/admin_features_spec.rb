require 'rails_helper'

RSpec.describe 'Admin features' do
  it 'lists features through the JWT-authenticated API' do
    feature = create(:feature_flag)

    get '/api/v1/admin/features', headers: auth_headers

    expect(response).to have_http_status(:ok)
    expect(response.parsed_body.fetch('features')).to contain_exactly(
      a_hash_including('name' => feature.name)
    )
  end
end
