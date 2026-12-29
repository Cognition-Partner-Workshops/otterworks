import express from 'express';
import { createServer, STATUS_CODES, type IncomingMessage } from 'http';
import type { Duplex } from 'stream';
import { Server as SocketIOServer } from 'socket.io';
import { WebSocketServer, type WebSocket } from 'ws';
import cors from 'cors';
import helmet from 'helmet';
import pino from 'pino';
import { loadConfig } from './config';
import { MetricsCollector } from './metrics';
import { createAuthMiddleware, type AuthenticatedUser } from './middleware/auth';
import { DocumentAccessService } from './services/document-access';
import { createPresenceRouter } from './handlers/presence-routes';
import { authorizeYjsUpgrade } from './handlers/yjs-upgrade';
import { RedisAdapter } from './services/redis-adapter';
import { DocumentStore } from './services/document-store';
import { AwarenessService } from './services/awareness';
import { PresenceHandler } from './handlers/presence';
import { setupCollaborationHandlers } from './handlers/collaboration';

// eslint-disable-next-line @typescript-eslint/no-var-requires
const { setupWSConnection } = require('y-websocket/bin/utils');

const config = loadConfig();

const logger = pino({
  level: config.logLevel,
  transport:
    process.env.NODE_ENV !== 'production'
      ? { target: 'pino-pretty', options: { colorize: true } }
      : undefined,
  base: { service: 'collab-service' },
});

const app = express();
const httpServer = createServer(app);
const metrics = new MetricsCollector();
const documentAccess = new DocumentAccessService(
  {
    baseUrl: config.documentService.url,
    timeoutMs: config.documentService.timeoutMs,
    cacheTtlMs: config.documentService.accessCacheTtlMs,
  },
  logger,
);

// Middleware
app.use(helmet());
app.use(
  cors({
    origin: config.cors.origins,
    credentials: true,
  }),
);
app.use(express.json());

// Health check
app.get('/health', async (_req, res) => {
  const redisHealthy = await redisAdapter.ping();
  const status = redisHealthy ? 'healthy' : 'degraded';
  res.status(redisHealthy ? 200 : 503).json({
    status,
    service: 'collab-service',
    timestamp: new Date().toISOString(),
    uptime: process.uptime(),
    redis: redisHealthy ? 'connected' : 'disconnected',
    activeDocuments: collabManager?.getDocumentCount() ?? 0,
  });
});

// Prometheus metrics endpoint
app.get('/metrics', async (_req, res) => {
  try {
    const metricsOutput = await metrics.getMetrics();
    res.type(metrics.getContentType()).send(metricsOutput);
  } catch (err) {
    logger.error({ err }, 'metrics_collection_failed');
    res.status(500).send('Error collecting metrics');
  }
});

// Socket.IO server
const io = new SocketIOServer(httpServer, {
  cors: {
    origin: config.cors.origins,
    credentials: true,
  },
  pingInterval: 25000,
  pingTimeout: 20000,
});

// JWT auth middleware for WebSocket
io.use(createAuthMiddleware(config.jwt.secret, logger));

// Initialize services
const redisAdapter = new RedisAdapter(
  {
    host: config.redis.host,
    port: config.redis.port,
    password: config.redis.password,
    db: config.redis.db,
    keyPrefix: config.redis.keyPrefix,
  },
  logger,
);

const documentStore = new DocumentStore(redisAdapter, logger, {
  documentTtl: config.persistence.documentTtlSeconds,
  snapshotTtl: config.persistence.snapshotTtlSeconds,
  maxSnapshots: config.persistence.maxSnapshotsPerDocument,
});

const awareness = new AwarenessService(logger);
const presenceHandler = new PresenceHandler(awareness, logger);

app.use(
  '/api/v1/collab',
  createPresenceRouter({
    presenceHandler,
    documentAccess,
    jwtSecret: config.jwt.secret,
    logger,
  }),
);

// Setup collaboration handlers
const collabManager = setupCollaborationHandlers(
  io,
  documentStore,
  awareness,
  presenceHandler,
  metrics,
  logger,
  documentAccess,
  config.persistence.intervalMs,
  config.persistence.snapshotIntervalMs,
);

// y-websocket server for TipTap/Yjs collaborative editing
interface AuthorizedUpgradeRequest extends IncomingMessage {
  user?: AuthenticatedUser;
  documentRoom?: string;
}

const wss = new WebSocketServer({ noServer: true });
wss.on('connection', (conn, req: AuthorizedUpgradeRequest) => {
  if (!req.user || !req.documentRoom) {
    conn.close(1008, 'Unauthorized');
    return;
  }
  (conn as WebSocket & { user?: AuthenticatedUser }).user = req.user;
  setupWSConnection(conn, req, { docName: req.documentRoom });
  logger.info(
    { documentRoom: req.documentRoom, userId: req.user.userId },
    'y-websocket_client_connected',
  );
});

function rejectUpgrade(socket: Duplex, status: number, reason: string): void {
  logger.warn({ status }, `y-websocket_connection_rejected: ${reason}`);
  socket.write(`HTTP/1.1 ${status} ${STATUS_CODES[status]}\r\nConnection: close\r\n\r\n`);
  socket.destroy();
}

async function handleYjsUpgrade(
  request: AuthorizedUpgradeRequest,
  socket: Duplex,
  head: Buffer,
): Promise<void> {
  const auth = await authorizeYjsUpgrade(
    request.url,
    request.headers,
    config.jwt.secret,
    documentAccess,
  );
  if (!auth.ok) {
    rejectUpgrade(socket, auth.status, auth.reason);
    return;
  }
  if (socket.destroyed) return;

  request.user = auth.user;
  request.documentRoom = auth.documentRoom;
  wss.handleUpgrade(request, socket, head, (ws) => {
    wss.emit('connection', ws, request);
  });
}

// Route WebSocket upgrades: Socket.IO paths go to Socket.IO, all others to y-websocket
httpServer.on('upgrade', (request, socket, head) => {
  if (request.url?.startsWith('/socket.io')) {
    // Socket.IO handles its own upgrades via its internal listener
    return;
  }

  handleYjsUpgrade(request, socket, head).catch((err) => {
    logger.error({ err }, 'y-websocket_upgrade_failed');
    if (!socket.destroyed) rejectUpgrade(socket, 500, 'internal error');
  });
});

// Start presence cleanup with document eviction callback
const presenceCleanupTimer = presenceHandler.startCleanupInterval(
  io,
  60000,
  300000,
  (documentId: string) => {
    collabManager.persistAndCleanupDocument(documentId).catch((err) => {
      logger.error({ err, documentId }, 'stale_cleanup_document_eviction_failed');
    });
  },
);

// Start server
async function start(): Promise<void> {
  try {
    await redisAdapter.connect();
    logger.info('redis_connected');
  } catch (err) {
    logger.warn({ err }, 'redis_connection_failed, starting without Redis persistence');
  }

  httpServer.listen(config.httpPort, '0.0.0.0', () => {
    logger.info({ port: config.httpPort }, 'collaboration_service_started');
  });
}

// Graceful shutdown
async function shutdown(signal: string): Promise<void> {
  logger.info({ signal }, 'shutdown_initiated');

  clearInterval(presenceCleanupTimer);
  await collabManager.stop();

  httpServer.close(() => {
    redisAdapter.disconnect();
    logger.info('collaboration_service_stopped');
    process.exit(0);
  });

  // Force exit after 10 seconds
  setTimeout(() => {
    logger.error('forced_shutdown_after_timeout');
    process.exit(1);
  }, 10000);
}

process.on('SIGTERM', () => shutdown('SIGTERM'));
process.on('SIGINT', () => shutdown('SIGINT'));

start().catch((err) => {
  logger.fatal({ err }, 'startup_failed');
  process.exit(1);
});
