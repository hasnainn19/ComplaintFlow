import createClient from "openapi-fetch";

import type { components, paths } from "./api-schema";

// Built into the site when it is compiled; set in web/.env.local, or in the host's settings
const baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;

if (!baseUrl) {
  throw new Error("NEXT_PUBLIC_API_BASE_URL is not set");
}

export const api = createClient<paths>({ baseUrl });

type Schemas = components["schemas"];

export type Stats = Schemas["StatsOut"];
export type EvalSummary = Schemas["EvalSummaryOut"];
export type Approach = Schemas["ApproachOut"];
export type ThresholdRow = Schemas["ThresholdRowOut"];

export type RecentComplaint = Schemas["RecentComplaintOut"];
export type Complaint = Schemas["ComplaintOut"];

export type ReviewItem = Schemas["ReviewItemOut"];
export type LabelOption = Schemas["LabelOptionOut"];
