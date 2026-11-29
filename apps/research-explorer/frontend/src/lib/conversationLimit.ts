/** The 50K-token limit on one conversation (D044). The server sends the numbers with the demos. */
export interface TokenLimits {
  token_limit: number;
  token_reserve: number;
}

export const DEFAULT_LIMITS: TokenLimits = { token_limit: 50_000, token_reserve: 12_000 };

/** A question is accepted only while the reserve for one more is left. The server applies the same rule. */
export const isFull = (used: number, limits: TokenLimits) => used + limits.token_reserve > limits.token_limit;

export const formatTokens = (n: number) => (n < 1000 ? String(n) : `${(n / 1000).toFixed(1).replace(/\.0$/, "")}K`);
