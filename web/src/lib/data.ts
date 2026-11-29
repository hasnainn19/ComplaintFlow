import { cacheLife } from "next/cache";

import {
  api,
  type EvalSummary,
  type LabelOption,
  type RecentComplaint,
  type ReviewQueue,
  type Sample,
  type Stats,
} from "./api";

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

export async function getSamples(): Promise<Sample[]> {
  "use cache";
  // The examples only change when the samples file is redeployed
  cacheLife("hours");

  const { data } = await api.GET("/complaints/samples");
  if (!data) {
    throw new Error("The example complaints could not be loaded");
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

export async function getReviewQueue(limit: number, offset: number): Promise<ReviewQueue> {
  const { data } = await api.GET("/review/queue", { params: { query: { limit, offset } } });
  if (!data) {
    throw new Error("The review queue could not be loaded");
  }

  return data;
}

/** The products and issues a reviewer can choose, or null if the API cannot offer them right now. */
export async function getReviewLabels(): Promise<LabelOption[] | null> {
  // A failure is not cached, so the next visit asks again
  try {
    return await fetchReviewLabels();
  } catch {
    return null;
  }
}

async function fetchReviewLabels(): Promise<LabelOption[]> {
  "use cache";
  // They only change when a new classifier is deployed
  cacheLife("hours");

  const { data } = await api.GET("/review/labels");
  if (!data) {
    throw new Error("The review choices could not be loaded");
  }

  return data;
}
