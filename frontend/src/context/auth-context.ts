import { createContext } from 'react'
import type { User } from '../types/domain'

export interface AuthContextValue {
  user: User | null
  loading: boolean
  sessionNotice: string
  login: (email: string, password: string) => Promise<void>
  register: (body: {
    name: string
    email: string
    password: string
    dob?: string
    phone?: string
    address?: string
  }) => Promise<void>
  activate: (body: {
    email: string
    activation_code: string
    password: string
  }) => Promise<void>
  logout: () => void
}

export const AuthContext = createContext<AuthContextValue | null>(null)
