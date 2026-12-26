/**
 * Single configuration point for the .NET Web API address.
 * Angular calls only the .NET API; AI provider keys stay on the server.
 */
export const API_CONFIG = {
  baseUrl: 'http://localhost:5000',
} as const;
