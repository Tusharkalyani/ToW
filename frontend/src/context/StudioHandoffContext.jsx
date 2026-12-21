import { createContext, useCallback, useContext, useMemo, useState } from 'react';

const StudioHandoffContext = createContext(null);

let handoffCounter = 0;

/**
 * Pure in-memory handoff for passing either a staged File or directly typed
 * text/Markdown from the public landing page into the Studio's Compose step
 * without touching localStorage.
 */
export function StudioHandoffProvider({ children }) {
  const [pendingUpload, setPendingUpload] = useState(null);

  const queueFile = useCallback((file) => {
    if (!file) return;
    handoffCounter += 1;
    setPendingUpload({ id: handoffCounter, kind: 'file', file });
  }, []);

  const queueText = useCallback((text) => {
    if (typeof text !== 'string' || !text.trim()) return;
    handoffCounter += 1;
    setPendingUpload({ id: handoffCounter, kind: 'text', text });
  }, []);

  const clearPendingUpload = useCallback((expectedId = null) => {
    setPendingUpload((prev) => {
      if (!prev) return null;
      if (expectedId !== null && prev.id !== expectedId) return prev;
      return null;
    });
  }, []);

  const value = useMemo(
    () => ({
      pendingUpload,
      queueFile,
      queueText,
      clearPendingUpload,
    }),
    [pendingUpload, queueFile, queueText, clearPendingUpload]
  );

  return (
    <StudioHandoffContext.Provider value={value}>
      {children}
    </StudioHandoffContext.Provider>
  );
}

export function useStudioHandoff() {
  const ctx = useContext(StudioHandoffContext);
  if (!ctx) {
    throw new Error('useStudioHandoff must be used within a StudioHandoffProvider');
  }
  return ctx;
}
