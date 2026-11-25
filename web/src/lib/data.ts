import { cacheLife } from "next/cache";

import { api, type EvalSummary, type RecentComplaint, type Stats } from "./api";

export async function getEvalSummary(): Promise<EvalSummary> {
  "use cache";
  // The scores only change when a new evaluation run is deployed
  cacheLife("hours");

  const { data } = await api.GET("/evals/summary");
  if (!data) {
    throw new Error("The evaluation results could not be loaded");
  }

  return data;
}

export async function getStats(): Promise<Stats> {
  const { data } = await api.GET("/stats");
  if (!data) {
    throw new Error("The pipeline totals could not be loaded");
  }

  return data;
}

export async function getRecentComplaints(): Promise<RecentComplaint[]> {
  const { data } = await api.GET("/complaints/recent");
  if (!data) {
    throw new Error("The newest complaints could not be loaded");
  }

  return data;
}
