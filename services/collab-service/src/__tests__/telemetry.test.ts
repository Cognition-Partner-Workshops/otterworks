import { Writable } from 'stream';
import { trace } from '@opentelemetry/api';
import { logs } from '@opentelemetry/api-logs';
import {
  InMemoryLogRecordExporter,
  LoggerProvider,
  SimpleLogRecordProcessor,
} from '@opentelemetry/sdk-logs';
import {
  BasicTracerProvider,
  InMemorySpanExporter,
  SimpleSpanProcessor,
} from '@opentelemetry/sdk-trace-base';
import { AsyncHooksContextManager } from '@opentelemetry/context-async-hooks';
import { context } from '@opentelemetry/api';
import pino from 'pino';
import { createOtelPinoHooks } from '../telemetry';

describe('collab-service OTel log bridge', () => {
  const prevEnabled = process.env.OTEL_ENABLED;
  const prevDisabled = process.env.OTEL_SDK_DISABLED;
  let contextManager: AsyncHooksContextManager;
  let tracerProvider: BasicTracerProvider;
  let loggerProvider: LoggerProvider;
  let logExporter: InMemoryLogRecordExporter;

  beforeAll(() => {
    contextManager = new AsyncHooksContextManager().enable();
    context.setGlobalContextManager(contextManager);

    tracerProvider = new BasicTracerProvider();
    tracerProvider.addSpanProcessor(new SimpleSpanProcessor(new InMemorySpanExporter()));
    tracerProvider.register();

    logExporter = new InMemoryLogRecordExporter();
    loggerProvider = new LoggerProvider();
    loggerProvider.addLogRecordProcessor(new SimpleLogRecordProcessor(logExporter));
    logs.setGlobalLoggerProvider(loggerProvider);
  });

  afterAll(async () => {
    process.env.OTEL_ENABLED = prevEnabled;
    process.env.OTEL_SDK_DISABLED = prevDisabled;
    await loggerProvider.shutdown();
    await tracerProvider.shutdown();
    contextManager.disable();
  });

  it('bridges pino logs with active trace_id/span_id while leaving stdout JSON unchanged', () => {
    process.env.OTEL_ENABLED = 'true';
    delete process.env.OTEL_SDK_DISABLED;

    const baselineChunks: string[] = [];
    const bridgedChunks: string[] = [];
    const fixedTime = () => ',"time":1700000000000';

    const baselineLogger = pino(
      { level: 'info', base: { service: 'collab-service' }, timestamp: fixedTime },
      new Writable({
        write(chunk, _enc, cb) {
          baselineChunks.push(chunk.toString());
          cb();
        },
      }),
    );

    const bridgedLogger = pino(
      {
        level: 'info',
        base: { service: 'collab-service' },
        timestamp: fixedTime,
        hooks: createOtelPinoHooks(),
      },
      new Writable({
        write(chunk, _enc, cb) {
          bridgedChunks.push(chunk.toString());
          cb();
        },
      }),
    );

    const tracer = trace.getTracer('test');
    let expectedTraceId = '';
    let expectedSpanId = '';

    tracer.startActiveSpan('test-span', (span) => {
      expectedTraceId = span.spanContext().traceId;
      expectedSpanId = span.spanContext().spanId;
      baselineLogger.info({ documentId: 'doc-1' }, 'document_synced');
      bridgedLogger.info({ documentId: 'doc-1' }, 'document_synced');
      span.end();
    });

    // Stdout JSON must be byte-for-byte identical to the uninstrumented logger.
    expect(bridgedChunks).toEqual(baselineChunks);

    const exportedLogs = logExporter.getFinishedLogRecords();
    const matched = exportedLogs.find((r) => r.body === 'document_synced');
    expect(matched).toBeDefined();
    expect(matched?.spanContext?.traceId).toBe(expectedTraceId);
    expect(matched?.spanContext?.spanId).toBe(expectedSpanId);
    expect(matched?.attributes?.documentId).toBe('doc-1');
  });
});
