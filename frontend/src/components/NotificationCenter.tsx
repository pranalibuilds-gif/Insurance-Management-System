import { useCallback, useEffect, useState } from 'react'
import { Bell, CheckCheck, Check, X } from 'lucide-react'
import { notificationsApi } from '../api/endpoints'
import { getApiError } from '../api/client'
import { formatDate, type NotificationItem } from '../types/domain'
import { useAuth } from '../context/useAuth'
import { useLocation } from 'react-router-dom'

export function NotificationCenter() {
  const { user } = useAuth()
  const { pathname } = useLocation()
  const [open, setOpen] = useState(false)
  const [filter, setFilter] = useState<'all' | 'unread'>('all')
  const [items, setItems] = useState<NotificationItem[]>([])
  const [unreadCount, setUnreadCount] = useState(0)
  const [error, setError] = useState('')

  const loadNotifications = useCallback(async () => {
    if (!user) return
    try {
      const page = await notificationsApi.list({
        page: 1,
        per_page: 30,
        ...(filter === 'unread' && { is_read: false }),
      })
      setItems(page.items)
      setUnreadCount(page.meta.unread_count)
      setError('')
    } catch (reason) {
      setError(getApiError(reason))
    }
  }, [filter, user])

  useEffect(() => {
    if (!user) return
    let active = true
    const refresh = async () => {
      try {
        const page = await notificationsApi.list({
          page: 1,
          per_page: 30,
          ...(filter === 'unread' && { is_read: false }),
        })
        if (active) {
          setItems(page.items)
          setUnreadCount(page.meta.unread_count)
          setError('')
        }
      } catch (reason) {
        if (active) setError(getApiError(reason))
      }
    }
    void refresh()
    const intervalId = window.setInterval(() => void refresh(), 60_000)
    return () => {
      active = false
      window.clearInterval(intervalId)
    }
  }, [filter, pathname, user])

  const markRead = async (id: string) => {
    try {
      await notificationsApi.markRead(id)
      await loadNotifications()
    } catch (reason) {
      setError(getApiError(reason))
    }
  }

  const markAllRead = async () => {
    try {
      await notificationsApi.markAllRead()
      await loadNotifications()
    } catch (reason) {
      setError(getApiError(reason))
    }
  }

  return (
    <>
      <button
        aria-expanded={open}
        aria-label={`Notifications${unreadCount ? `, ${unreadCount} unread` : ''}`}
        className="relative rounded-xl border border-slate-200 p-2.5 text-slate-500 hover:bg-slate-50"
        onClick={() => setOpen((value) => !value)}
        type="button"
      >
        <Bell size={17} />
        {unreadCount > 0 && (
          <span className="absolute -right-2 -top-2 min-w-5 rounded-full bg-indigo-600 px-1 text-center text-[10px] font-bold leading-5 text-white">
            {unreadCount > 99 ? '99+' : unreadCount}
          </span>
        )}
      </button>
      {open && (
        <div
          className="fixed inset-0 z-40"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setOpen(false)
          }}
        >
          <aside
            aria-label="Notifications"
            className="absolute right-4 top-[84px] flex max-h-[calc(100vh-7rem)] w-[min(26rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl sm:right-8"
          >
            <div className="flex items-center justify-between border-b border-slate-100 p-4">
              <div>
                <h2 className="font-bold text-slate-900">Notifications</h2>
                <p className="mt-0.5 text-xs text-slate-500">{unreadCount} unread</p>
              </div>
              <button
                aria-label="Close notifications"
                className="rounded-lg p-2 text-slate-400 hover:bg-slate-100"
                onClick={() => setOpen(false)}
                type="button"
              >
                <X size={17} />
              </button>
            </div>
            <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
              <div className="flex gap-1">
                {(['all', 'unread'] as const).map((value) => (
                  <button
                    className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${filter === value ? 'bg-indigo-50 text-indigo-700' : 'text-slate-500 hover:bg-slate-50'}`}
                    key={value}
                    onClick={() => setFilter(value)}
                    type="button"
                  >
                    {value === 'all' ? 'All' : 'Unread'}
                  </button>
                ))}
              </div>
              <button
                className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-700 disabled:text-slate-300"
                disabled={!unreadCount}
                onClick={() => void markAllRead()}
                type="button"
              >
                <CheckCheck size={14} /> Mark all read
              </button>
            </div>
            {error && (
              <p className="mx-4 mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700" role="alert">
                {error}
              </p>
            )}
            <div className="min-h-24 flex-1 divide-y divide-slate-100 overflow-y-auto">
              {items.length ? items.map((item) => (
                <article className={`p-4 ${item.is_read ? 'bg-white' : 'bg-indigo-50/40'}`} key={item.id}>
                  <div className="flex items-start gap-3">
                    <span className={`mt-1 size-2 shrink-0 rounded-full ${item.is_read ? 'bg-slate-200' : 'bg-indigo-500'}`} />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-start justify-between gap-2">
                        <h3 className="text-sm font-semibold text-slate-800">{item.title}</h3>
                        {!item.is_read && (
                          <button
                            aria-label={`Mark ${item.title} as read`}
                            className="rounded p-1 text-indigo-700 hover:bg-indigo-100"
                            onClick={() => void markRead(item.id)}
                            title="Mark as read"
                            type="button"
                          >
                            <Check size={15} />
                          </button>
                        )}
                      </div>
                      <p className="mt-1 text-xs leading-5 text-slate-600">{item.message}</p>
                      <p className="mt-2 text-[10px] text-slate-400">{formatDate(item.created_at)} · {item.event_type.replaceAll('_', ' ')}</p>
                    </div>
                  </div>
                </article>
              )) : (
                <p className="px-5 py-10 text-center text-sm text-slate-500">
                  {filter === 'unread' ? 'You are all caught up.' : 'No notifications yet.'}
                </p>
              )}
            </div>
          </aside>
        </div>
      )}
    </>
  )
}
