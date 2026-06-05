import { getSearchStatus, type ScanStatus } from "@/lib/api";
import { useCallback, useEffect, useRef, useState } from "react";

const POLL_MS = 2000;
const CONTACTS_REFRESH_BATCH = 5;

type Snapshot = {
  processed: number;
  jobsFound: number;
  newJobs: number;
  contactsFound: number;
  emailsFound: number;
};

export function useBackgroundTask(onProgress?: () => void) {
  const [running, setRunning] = useState(false);
  const [status, setStatus] = useState<ScanStatus | null>(null);
  const snapshotRef = useRef<Snapshot>({
    processed: 0,
    jobsFound: 0,
    newJobs: 0,
    contactsFound: 0,
    emailsFound: 0,
  });
  const onProgressRef = useRef(onProgress);
  onProgressRef.current = onProgress;

  const maybeRefresh = useCallback((next: ScanStatus) => {
    const processed = Number(next.stats?.jobs_processed ?? 0);
    const jobsFound = Number(next.stats?.jobs_found ?? 0);
    const newJobs = Number(next.stats?.new_jobs ?? 0);
    const contactsFound = Number(next.stats?.contacts_found ?? 0);
    const emailsFound = Number(next.stats?.emails_found ?? 0);
    const snap = snapshotRef.current;

    const contactsBatchCrossed =
      Math.floor(contactsFound / CONTACTS_REFRESH_BATCH) >
      Math.floor(snap.contactsFound / CONTACTS_REFRESH_BATCH);
    const emailsBatchCrossed =
      Math.floor(emailsFound / 2) > Math.floor(snap.emailsFound / 2);

    const changed =
      processed > snap.processed ||
      jobsFound > snap.jobsFound ||
      newJobs > snap.newJobs ||
      contactsBatchCrossed ||
      emailsBatchCrossed ||
      next.status === "done" ||
      next.status === "error";

    if (changed) {
      snapshotRef.current = { processed, jobsFound, newJobs, contactsFound, emailsFound };
      onProgressRef.current?.();
    }
  }, []);

  const applyStatus = useCallback(
    (next: ScanStatus) => {
      setStatus(next);
      if (next.status === "running") {
        setRunning(true);
        maybeRefresh(next);
      } else if (next.status === "done" || next.status === "error") {
        setRunning(false);
        maybeRefresh(next);
      } else if (next.status === "idle") {
        setRunning(false);
      }
    },
    [maybeRefresh]
  );

  const refreshStatus = useCallback(async () => {
    const next = await getSearchStatus();
    applyStatus(next);
    return next;
  }, [applyStatus]);

  const markStarted = useCallback(() => {
    snapshotRef.current = { processed: 0, jobsFound: 0, newJobs: 0, contactsFound: 0, emailsFound: 0 };
    setRunning(true);
    setStatus({ status: "running", messages: ["Initialisation…"], stats: {} });
  }, []);

  useEffect(() => {
    void refreshStatus();
  }, [refreshStatus]);

  useEffect(() => {
    if (!running) return;
    const poll = window.setInterval(() => {
      void refreshStatus();
    }, POLL_MS);
    return () => window.clearInterval(poll);
  }, [running, refreshStatus]);

  return { running, status, markStarted, refreshStatus, setRunning };
}
