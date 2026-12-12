/* Utilidades y etiquetas compartidas de la UI de tesis. */

export interface Tone {
  label: string;
  badge: string;
  text: string;
}

export const ACTION_META: Record<string, Tone> = {
  buy: {
    label: "Comprar",
    badge: "border-green-500/40 bg-green-500/10 text-green-400",
    text: "text-green-400",
  },
  hold: {
    label: "Mantener",
    badge: "border-amber-500/40 bg-amber-500/10 text-amber-400",
    text: "text-amber-400",
  },
  avoid: {
    label: "Evitar",
    badge: "border-red-500/40 bg-red-500/10 text-red-400",
    text: "text-red-400",
  },
};

export const GATE_META: Record<string, Tone> = {
  approved: {
    label: "Aprobada",
    badge: "border-green-500/40 bg-green-500/10 text-green-400",
    text: "text-green-400",
  },
  needs_review: {
    label: "En revisión",
    badge: "border-amber-500/40 bg-amber-500/10 text-amber-400",
    text: "text-amber-400",
  },
  rejected: {
    label: "Rechazada",
    badge: "border-red-500/40 bg-red-500/10 text-red-400",
    text: "text-red-400",
  },
  not_applicable: {
    label: "No aplica",
    badge: "border-tradeo-border bg-tradeo-bg text-tradeo-muted",
    text: "text-tradeo-muted",
  },
};

const FALLBACK_TONE: Tone = {
  label: "Desconocido",
  badge: "border-tradeo-border bg-tradeo-bg text-tradeo-muted",
  text: "text-tradeo-muted",
};

export const EVIDENCE_LABELS: Record<string, string> = {
  price: "Precio",
  indicator: "Indicador",
  news: "Noticia",
  observation: "Observación",
  chart_vision: "Visión del gráfico",
};

const SIGNAL_STATUS: Record<string, string> = {
  created: "Creada",
  active: "Activa",
  executed: "Ejecutada",
  expired: "Expirada",
  rejected: "Rechazada",
};

const POSITION_STATUS: Record<string, string> = {
  open: "Abierta",
  closed: "Cerrada",
};

const GATE_REASON_MAP: Record<string, string> = {
  "No aplica: acción hold": "No aplica: la acción propuesta es mantener.",
  "No aplica: acción avoid": "No aplica: la acción propuesta es evitar.",
};

const PRICE_FORMAT = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const QTY_FORMAT = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 4,
});

export function metaFor(
  table: Record<string, Tone>,
  value: string | null | undefined,
): Tone {
  if (!value) return FALLBACK_TONE;
  return table[value] ?? { ...FALLBACK_TONE, label: value };
}

export function actionLabel(value: string | null | undefined): string {
  return metaFor(ACTION_META, value).label;
}

export function gateLabel(value: string | null | undefined): string {
  return metaFor(GATE_META, value).label;
}

export function signalStatusLabel(
  value: string | null | undefined,
): string {
  if (!value) return "—";
  return SIGNAL_STATUS[value] ?? value;
}

export function positionStatusLabel(
  value: string | null | undefined,
): string {
  if (!value) return "—";
  return POSITION_STATUS[value] ?? value;
}

export function localizeGateReason(reason: string): string {
  return GATE_REASON_MAP[reason] ?? reason;
}

export function fmtPct(
  value: number | null | undefined,
  digits = 1,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return `${(value * 100).toFixed(digits)}%`;
}

export function fmtNum(
  value: number | null | undefined,
  digits = 2,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return value.toFixed(digits);
}

export function fmtMoney(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return `$${PRICE_FORMAT.format(value)}`;
}

export function fmtQty(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return QTY_FORMAT.format(value);
}

export function fmtHorizon(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return `${Math.round(value)} días`;
}

export function fmtDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("es-DO", {
    dateStyle: "short",
    timeStyle: "short",
  });
}

export function errorText(reason: unknown): string {
  if (reason instanceof Error) return reason.message;
  if (typeof reason === "string") return reason;
  return "Error desconocido";
}

export function pnlTone(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "text-tradeo-text";
  }
  return value >= 0 ? "text-green-400" : "text-red-400";
}

export function isRecord(
  value: unknown,
): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function asString(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

export function asNullableString(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

export function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function asBoolean(value: unknown): boolean | null {
  return typeof value === "boolean" ? value : null;
}

export function stringList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}
