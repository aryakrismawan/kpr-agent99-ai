/**
 * Detail-page URLs. Detail pages take the id as a query parameter (not a path segment) so the
 * dashboard can be built as a fully static site (`output: "export"`, e.g. Cloudflare).
 */
export const leadHref = (id: number | string) => `/leads/view?id=${id}`;
export const campaignHref = (id: number | string) => `/campaigns/view?id=${id}`;
