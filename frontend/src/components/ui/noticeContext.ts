import { createContext, useContext } from "react";

export const NoticeContext = createContext<(message: string) => void>(() => undefined);

/** Confirm in a few words that something was done. Errors belong next to what failed. */
export const useNotice = () => useContext(NoticeContext);
