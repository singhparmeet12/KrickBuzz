export type UserRole = "FAN" | "ADMIN";

export interface PublicUser {
  id: string;
  name: string;
  email: string;
  role: UserRole;
}

export type MatchStatus = "UPCOMING" | "LIVE" | "INNINGS_BREAK" | "COMPLETED";

export interface MatchSummary {
  id: string;
  name: string;
  status: MatchStatus;
  battingTeam: string;
  bowlingTeam: string;
  currentInnings: number;
  totalRuns: number;
  totalWickets: number;
  oversDisplay: string;
  runRate: number;
  requiredRunRate: number | null;
  targetRuns: number | null;
  oversLimit: number;
  lastSeq: number;
  resultSummary?: string;
  // Extra fields returned on live WS match payloads
  legalBalls?: number;
  extrasTotal?: number;
  runsRemaining?: number | null;
  remainingBalls?: number;
  currentStriker?: string;
  currentNonStriker?: string;
  currentBowler?: string;
}

export interface BallCommentary {
  text: string;
  source: "ai" | "fallback";
  status: "GENERATED" | "FALLBACK";
  createdAt: string;
}

export interface BallRecord {
  seq: number;
  innings: number;
  overNumber: number;
  ballNumber: number;
  batterRuns: number;
  extraRuns: number;
  totalRuns: number;
  extraType: "WIDE" | "NO_BALL" | "BYE" | "LEG_BYE" | null;
  isLegal: boolean;
  isWicket: boolean;
  dismissalType: "BOWLED" | "CAUGHT" | "LBW" | "RUN_OUT" | "STUMPED" | null;
  striker: string;
  nonStriker: string;
  bowler: string;
  createdAt: string;
  commentary: BallCommentary | null;
}

export type PredictionBucket = "0-5" | "6-10" | "11+";

export interface PredictionRecord {
  id: string;
  matchId: string;
  innings: number;
  over: number;
  bucket: PredictionBucket;
  status: "PENDING" | "LOCKED" | "SCORED";
  points: number | null;
  actualRuns: number | null;
  actualBucket: PredictionBucket | null;
  createdAt: string;
  scoredAt: string | null;
}

export interface LeaderboardEntry {
  rank: number;
  userId: string;
  name: string;
  totalPoints: number;
  correctPredictions: number;
  totalPredictions: number;
  accuracy: number;
}

export interface ChatRecord {
  id: string;
  matchId?: string;
  displayName: string;
  text: string;
  moderationStatus?: "APPROVED" | "FALLBACK_APPROVED";
  createdAt: string;
}

export interface AskResponse {
  answer: string;
}

// Native Django Channels WebSocket event union (/ws?matchId=<id>&since=<seq>)
export interface WsBallEvent {
  type: "ball";
  seq: number;
  matchId: string;
  innings: number;
  over: number;
  ballNumber: number;
  batterRuns: number;
  extraRuns: number;
  totalRuns: number;
  extraType: BallRecord["extraType"];
  isLegal: boolean;
  isWicket: boolean;
  dismissalType: BallRecord["dismissalType"];
  striker: string;
  nonStriker: string;
  bowler: string;
  createdAt: string;
  ball?: BallRecord;
  match?: MatchSummary | null;
}

export interface WsLeaderboardEvent {
  type: "leaderboard";
  matchId: string;
  innings?: number;
  over?: number;
  actualRuns?: number;
  actualBucket?: PredictionBucket;
  rankings: LeaderboardEntry[];
}

export interface WsChatEvent {
  type: "chat";
  matchId: string;
  message: {
    id: string;
    displayName: string;
    text: string;
    createdAt: string;
  };
}

export interface WsCommentaryEvent {
  type: "commentary";
  matchId: string;
  seq: number;
  text: string;
  createdAt: string;
  source: "ai" | "fallback";
}

export interface WsErrorEvent {
  type: "error";
  detail: string;
}

export type WsEvent =
  | WsBallEvent
  | WsLeaderboardEvent
  | WsChatEvent
  | WsCommentaryEvent
  | WsErrorEvent;

export type ConnectionState = "connecting" | "live" | "reconnecting" | "offline";
