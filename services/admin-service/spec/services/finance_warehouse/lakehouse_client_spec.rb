require 'rails_helper'

RSpec.describe FinanceWarehouse::LakehouseClient do
  subject(:client) { described_class.new(url: 'http://localhost:8765/', get: get) }

  let(:response) { Net::HTTPOK.new('1.1', '200', 'OK') }
  let(:get) { double('HTTP getter') }

  before do
    allow(get).to receive(:call).with(URI('http://localhost:8765/queries/admin_summary')).and_return(response)
  end

  it 'does not connect at initialization' do
    expect(get).not_to receive(:call)
    expect(client).to be_a(described_class)
  end

  it 'reads rows' do
    allow(response).to receive(:body).and_return('[{"VALUE":"1"}]')
    expect(client.query('admin_summary')).to eq([{ 'VALUE' => '1' }])
  end

  it 'returns empty results' do
    allow(response).to receive(:body).and_return('[]')
    expect(client.query('admin_summary')).to eq([])
  end

  it 'sanitizes transport errors' do
    allow(get).to receive(:call).and_raise(StandardError, 'private URL')
    expect { client.query('admin_summary') }.to raise_error(described_class::Unavailable, 'finance warehouse unavailable')
  end

  it 'rejects unsuccessful responses' do
    allow(get).to receive(:call).and_return(Net::HTTPServiceUnavailable.new('1.1', '503', 'Unavailable'))
    expect { client.query('admin_summary') }.to raise_error(described_class::Unavailable)
  end
end
