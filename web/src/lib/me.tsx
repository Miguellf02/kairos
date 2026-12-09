import { createContext, useContext } from 'react'
import type { Me } from './types'

/** La cuenta con sesión abierta (null mientras carga). */
export const MeContext = createContext<Me | null>(null)
export const useMe = () => useContext(MeContext)
