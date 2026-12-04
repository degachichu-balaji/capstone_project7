import { FormEvent, useEffect, useState } from "react";
import { LogOut, Power } from "lucide-react";
import { ApiClient } from "./api";
import { UserProfile } from "./auth-types";
import { useAuth } from "./AuthContext";
import LoginPage from "./LoginPage";

type DeviceStatus = "online" | "offline";
type DeviceType = "router" | "switch" | "server";

type Device = {
  device_id: string;
  name: string;
  device_type: DeviceType;
  ip_address: string;
  status: DeviceStatus;
};

type DeviceSummary = {
  total_devices: number;
  online_count: number;
  offline_count: number;
  device_types: DeviceType[];
};

type DeviceTypeStatusCount = {
  device_type: DeviceType;
  status: DeviceStatus;
  count: number;
};

type DeviceAlertCount = {
  device_id: string;
  name: string;
  device_type: DeviceType;
  status: DeviceStatus;
  alert_count: number;
};

type LatestDeviceAlert = {
  id: number;
  device_id: string;
  message: string;
  timestamp: string;
};

type DeviceAnalytics = {
  total_devices: number;
  online_count: number;
  offline_count: number;
  counts_by_type_and_status: DeviceTypeStatusCount[];
  total_alerts: number;
  alert_counts_per_device: DeviceAlertCount[];
  repeated_alert_devices: DeviceAlertCount[];
  latest_alerts: LatestDeviceAlert[];
};

type DeviceDraft = Omit<Device, "status"> & { status: DeviceStatus };

const emptyDraft: DeviceDraft = {
  device_id: "",
  name: "",
  device_type: "router",
  ip_address: "",
  status: "online",
};

function isDevice(value: unknown): value is Device {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const device = value as Record<string, unknown>;
  return (
    typeof device.device_id === "string" &&
    typeof device.name === "string" &&
    (device.device_type === "router" ||
      device.device_type === "switch" ||
      device.device_type === "server") &&
    typeof device.ip_address === "string" &&
    (device.status === "online" || device.status === "offline")
  );
}

function isDeviceSummary(value: unknown): value is DeviceSummary {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const summary = value as Record<string, unknown>;
  return (
    typeof summary.total_devices === "number" &&
    typeof summary.online_count === "number" &&
    typeof summary.offline_count === "number" &&
    Array.isArray(summary.device_types)
  );
}

function isDeviceAnalytics(value: unknown): value is DeviceAnalytics {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const analytics = value as Record<string, unknown>;
  return (
    typeof analytics.total_devices === "number" &&
    typeof analytics.online_count === "number" &&
    typeof analytics.offline_count === "number" &&
    Array.isArray(analytics.counts_by_type_and_status) &&
    analytics.counts_by_type_and_status.every(
      (row) =>
        typeof row === "object" &&
        row !== null &&
        "device_type" in row &&
        (row.device_type === "router" ||
          row.device_type === "switch" ||
          row.device_type === "server") &&
        "status" in row &&
        (row.status === "online" || row.status === "offline") &&
        "count" in row &&
        typeof row.count === "number",
    ) &&
    typeof analytics.total_alerts === "number" &&
    Array.isArray(analytics.alert_counts_per_device) &&
    analytics.alert_counts_per_device.every(isDeviceAlertCount) &&
    Array.isArray(analytics.repeated_alert_devices) &&
    analytics.repeated_alert_devices.every(isDeviceAlertCount) &&
    Array.isArray(analytics.latest_alerts) &&
    analytics.latest_alerts.every(isLatestDeviceAlert)
  );
}

function isDeviceAlertCount(value: unknown): value is DeviceAlertCount {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const alertCount = value as Record<string, unknown>;
  return (
    typeof alertCount.device_id === "string" &&
    typeof alertCount.name === "string" &&
    (alertCount.device_type === "router" ||
      alertCount.device_type === "switch" ||
      alertCount.device_type === "server") &&
    (alertCount.status === "online" || alertCount.status === "offline") &&
    typeof alertCount.alert_count === "number"
  );
}

function isLatestDeviceAlert(value: unknown): value is LatestDeviceAlert {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const alert = value as Record<string, unknown>;
  return (
    typeof alert.id === "number" &&
    typeof alert.device_id === "string" &&
    typeof alert.message === "string" &&
    typeof alert.timestamp === "string"
  );
}

function App() {
  const { session, logout } = useAuth();
  return session ? <Dashboard user={session.user} api={session.api} logout={logout} /> : <LoginPage />;
}

function Dashboard({ user, api, logout }: { user: UserProfile; api: ApiClient; logout: () => void }) {
  const [devices, setDevices] = useState<Device[]>([]);
  const [summary, setSummary] = useState<DeviceSummary | null>(null);
  const [analytics, setAnalytics] = useState<DeviceAnalytics | null>(null);
  const [analyticsLoading, setAnalyticsLoading] = useState(true);
  const [analyticsError, setAnalyticsError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | DeviceStatus>("all");
  const [typeFilter, setTypeFilter] = useState<"all" | DeviceType>("all");
  const [draft, setDraft] = useState<DeviceDraft>(emptyDraft);
  const [formError, setFormError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [isFormOpen, setIsFormOpen] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [updatingDevice, setUpdatingDevice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const isAdmin = user.role === "admin";

  useEffect(() => {
    if (!isFormOpen) {
      return;
    }

    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape" && !submitting) {
        setIsFormOpen(false);
      }
    }

    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [isFormOpen, submitting]);

  useEffect(() => {
    const controller = new AbortController();

    async function loadDashboard() {
      setLoading(true);
      setAnalyticsLoading(true);
      setError(null);
      setAnalyticsError(null);
      const params = new URLSearchParams();
      if (search.trim()) params.set("search", search.trim());
      if (statusFilter !== "all") params.set("status", statusFilter);
      if (typeFilter !== "all") params.set("device_type", typeFilter);
      const query = params.size > 0 ? `?${params.toString()}` : "";

      const results = await Promise.allSettled([
        api.request(`/devices${query}`, { signal: controller.signal }),
        api.request("/devices/summary", { signal: controller.signal }),
        api.request("/analytics/devices", { signal: controller.signal }),
      ]);

      if (controller.signal.aborted) {
        return;
      }

      try {
        const [deviceResult, summaryResult] = results;
        if (deviceResult.status === "rejected") throw deviceResult.reason;
        if (summaryResult.status === "rejected") throw summaryResult.reason;

        const [devicePayload, summaryPayload] = [
          deviceResult.value,
          summaryResult.value,
        ];
        if (!Array.isArray(devicePayload) || !devicePayload.every(isDevice)) {
          throw new Error("Device service returned an unexpected response.");
        }
        if (!isDeviceSummary(summaryPayload)) {
          throw new Error("Summary service returned an unexpected response.");
        }
        setDevices(devicePayload);
        setSummary(summaryPayload);
      } catch (reason) {
        if (!controller.signal.aborted && reason instanceof Error && reason.name !== "AbortError") {
          setError(reason.message || "Unable to load devices.");
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }

      const analyticsResult = results[2];
      try {
        if (analyticsResult.status === "rejected") {
          throw analyticsResult.reason;
        }
        const analyticsPayload = analyticsResult.value;
        if (!isDeviceAnalytics(analyticsPayload)) {
          throw new Error("Analytics service returned an unexpected response.");
        }
        setAnalytics(analyticsPayload);
      } catch (reason) {
        if (!controller.signal.aborted && reason instanceof Error && reason.name !== "AbortError") {
          setAnalytics(null);
          setAnalyticsError(reason.message || "Unable to load analytics.");
        }
      } finally {
        if (!controller.signal.aborted) setAnalyticsLoading(false);
      }
    }

    void loadDashboard();
    return () => controller.abort();
  }, [api, search, statusFilter, typeFilter, refreshKey]);

  async function registerDevice(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    setSuccess(null);

    const requestBody = {
      ...draft,
      device_id: draft.device_id.trim(),
      name: draft.name.trim(),
      ip_address: draft.ip_address.trim(),
    };
    if (!requestBody.device_id || !requestBody.name) {
      setFormError("Device ID and device name are required.");
      return;
    }

    setSubmitting(true);

    try {
      const responseBody = await api.request("/devices", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(requestBody),
      });
      if (!isDevice(responseBody)) {
        throw new Error("Device service returned an unexpected response.");
      }

      setSuccess(`Device “${responseBody.name}” was registered.`);
      setDraft(emptyDraft);
      setIsFormOpen(false);
      setSearch("");
      setStatusFilter("all");
      setTypeFilter("all");
      setRefreshKey((key) => key + 1);
    } catch (reason) {
      if (reason instanceof Error && reason.name !== "AbortError") {
        setFormError(reason.message || "Unable to register the device.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function changeStatus(device: Device) {
    if (!isAdmin || updatingDevice) return;
    setUpdatingDevice(device.device_id);
    setActionError(null);
    try {
      await api.request(`/devices/${encodeURIComponent(device.device_id)}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: device.status === "online" ? "offline" : "online" }),
      });
      setRefreshKey((key) => key + 1);
    } catch (reason) {
      if (reason instanceof Error && reason.name !== "AbortError") setActionError(reason.message);
    } finally {
      setUpdatingDevice(null);
    }
  }

  function openRegistrationForm() {
    setDraft(emptyDraft);
    setFormError(null);
    setSuccess(null);
    setIsFormOpen(true);
  }

  function clearFilters() {
    setSearch("");
    setStatusFilter("all");
    setTypeFilter("all");
  }

  return (
    <main className="page-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="NetPulse home">
          <span className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 32 32" fill="none">
              <path d="M4 17h6l3-9 6 17 3-8h6" />
            </svg>
          </span>
          <span>NetPulse</span>
        </a>
        <div className="account-controls">
          <div className="account-identity"><strong>{user.username}</strong><span>{user.role}</span></div>
          <button type="button" className="logout-button" onClick={logout} aria-label="Log out" title="Log out"><LogOut size={18} aria-hidden="true" /></button>
        </div>
      </header>

      <section className="dashboard" aria-labelledby="page-title">
        <div className="page-heading">
          <div>
            <p className="eyebrow">OVERVIEW</p>
            <h1 id="page-title">Network dashboard</h1>
            <p className="subtitle">Monitor your connected infrastructure at a glance.</p>
          </div>
          <div className="updated-label">
            <span className="updated-dot" aria-hidden="true" />
            Live inventory
          </div>
        </div>
        {isAdmin && <div className="dashboard-actions">
          <button className="primary-button add-device-button" type="button" onClick={openRegistrationForm}>
            <span aria-hidden="true">+</span>
            Add Device
          </button>
        </div>}
        {success && <p className="form-feedback form-success" role="status">{success}</p>}
        {actionError && <p className="form-feedback form-error" role="alert">{actionError}</p>}

        {error ? (
          <div className="message error-message" role="alert">
            <strong>Couldn’t load the device inventory.</strong>
            <span>{error}</span>
          </div>
        ) : (
          <>
            <section className="summary-grid" aria-label="Device summary">
              <SummaryCard
                label="Total Devices"
                value={summary?.total_devices ?? 0}
                icon="grid"
                tone="violet"
                loading={loading || summary === null}
              />
              <SummaryCard
                label="Online Devices"
                value={summary?.online_count ?? 0}
                icon="pulse"
                tone="green"
                loading={loading || summary === null}
              />
              <SummaryCard
                label="Offline Devices"
                value={summary?.offline_count ?? 0}
                icon="offline"
                tone="amber"
                loading={loading || summary === null}
              />
            </section>

            <AnalyticsPanels
              analytics={analytics}
              loading={analyticsLoading}
              error={analyticsError}
            />

            <section className="inventory-card" aria-labelledby="inventory-title">
              <div className="inventory-heading">
                <div>
                  <h2 id="inventory-title">Device inventory</h2>
                  <p>Search and filter registered devices</p>
                </div>
                <span className="record-count">
                  {loading ? "Loading" : `${devices.length} records`}
                </span>
              </div>

              <div className="filter-bar">
                <label className="search-field">
                  <span className="sr-only">Search devices</span>
                  <input
                    type="search"
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                    placeholder="Search ID, name or IP address"
                  />
                </label>
                <label>
                  <span className="sr-only">Filter by status</span>
                  <select
                    value={statusFilter}
                    onChange={(event) =>
                      setStatusFilter(event.target.value as "all" | DeviceStatus)
                    }
                  >
                    <option value="all">All statuses</option>
                    <option value="online">Online</option>
                    <option value="offline">Offline</option>
                  </select>
                </label>
                <label>
                  <span className="sr-only">Filter by device type</span>
                  <select
                    value={typeFilter}
                    onChange={(event) =>
                      setTypeFilter(event.target.value as "all" | DeviceType)
                    }
                  >
                    <option value="all">All types</option>
                    <option value="router">Router</option>
                    <option value="switch">Switch</option>
                    <option value="server">Server</option>
                  </select>
                </label>
              </div>
              <div className="filter-actions">
                <button
                  className="secondary-button"
                  type="button"
                  onClick={clearFilters}
                  disabled={!search && statusFilter === "all" && typeFilter === "all"}
                >
                  Clear Filters
                </button>
              </div>

              {loading ? (
                <div className="message loading-message" role="status" aria-live="polite">
                  <span className="spinner" aria-hidden="true" />
                  Loading device inventory…
                </div>
              ) : devices.length === 0 ? (
                <div className="message empty-message" role="status">
                  <span className="empty-icon" aria-hidden="true">⌁</span>
                  <strong>No matching devices</strong>
                  <span>Try changing your search or filters.</span>
                </div>
              ) : (
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th scope="col">Device</th>
                        <th scope="col">Device ID</th>
                        <th scope="col">Type</th>
                        <th scope="col">IP address</th>
                        <th scope="col">Status</th>
                        {isAdmin && <th scope="col">Action</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {devices.map((device) => (
                        <tr key={device.device_id}>
                          <td>
                            <span className={`device-icon ${device.device_type}`} aria-hidden="true">
                              {device.device_type === "router"
                                ? "↗"
                                : device.device_type === "switch"
                                  ? "⇄"
                                  : "▤"}
                            </span>
                            <span className="device-name">{device.name}</span>
                          </td>
                          <td className="device-id">{device.device_id}</td>
                          <td><span className="type-label">{device.device_type}</span></td>
                          <td className="ip-address">{device.ip_address}</td>
                          <td>
                            <span className={`status-badge ${device.status}`}>
                              <span className="status-dot" aria-hidden="true" />
                              {device.status}
                            </span>
                          </td>
                          {isAdmin && <td><button className="status-action" type="button" disabled={updatingDevice !== null} onClick={() => void changeStatus(device)} aria-label={`Set ${device.device_id} ${device.status === "online" ? "offline" : "online"}`} title={`Set ${device.status === "online" ? "offline" : "online"}`}><Power size={16} aria-hidden="true" /></button></td>}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )}
        <footer className="footer">NetPulse <span>·</span> Network monitoring</footer>
      </section>
      {isAdmin && isFormOpen && (
        <div
          className="registration-overlay"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget && !submitting) {
              setIsFormOpen(false);
            }
          }}
        >
          <section
            className="registration-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="add-device-title"
          >
            <div className="registration-heading">
              <div>
                <p className="eyebrow">INVENTORY</p>
                <h2 id="add-device-title">Add Device</h2>
                <p>Register a device in your network inventory.</p>
              </div>
              <button
                className="icon-button"
                type="button"
                aria-label="Close registration form"
                onClick={() => setIsFormOpen(false)}
                disabled={submitting}
              >
                ×
              </button>
            </div>
            <form className="device-form" onSubmit={registerDevice}>
              <label>
                Device ID
                <input
                  required
                  value={draft.device_id}
                  onChange={(event) => setDraft({ ...draft, device_id: event.target.value })}
                  placeholder="e.g. router-west-01"
                  autoComplete="off"
                  autoFocus
                />
              </label>
              <label>
                Device name
                <input
                  required
                  value={draft.name}
                  onChange={(event) => setDraft({ ...draft, name: event.target.value })}
                  placeholder="e.g. West office router"
                />
              </label>
              <label>
                Device type
                <select
                  value={draft.device_type}
                  onChange={(event) =>
                    setDraft({ ...draft, device_type: event.target.value as DeviceType })
                  }
                >
                  <option value="router">Router</option>
                  <option value="switch">Switch</option>
                  <option value="server">Server</option>
                </select>
              </label>
              <label>
                IPv4 address
                <input
                  required
                  type="text"
                  inputMode="decimal"
                  pattern="^(?:(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])\.){3}(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])$"
                  title="Enter a valid IPv4 address, such as 192.168.1.10."
                  value={draft.ip_address}
                  onChange={(event) => setDraft({ ...draft, ip_address: event.target.value })}
                  placeholder="192.168.1.10"
                />
              </label>
              <label>
                Initial status
                <select
                  value={draft.status}
                  onChange={(event) =>
                    setDraft({ ...draft, status: event.target.value as DeviceStatus })
                  }
                >
                  <option value="online">Online</option>
                  <option value="offline">Offline</option>
                </select>
              </label>
              {formError && <p className="form-feedback form-error" role="alert">{formError}</p>}
              <div className="registration-actions">
                <button
                  className="secondary-button"
                  type="button"
                  onClick={() => setIsFormOpen(false)}
                  disabled={submitting}
                >
                  Cancel
                </button>
                <button className="primary-button" type="submit" disabled={submitting}>
                  {submitting ? "Adding device…" : "Add Device"}
                </button>
              </div>
            </form>
          </section>
        </div>
      )}
    </main>
  );
}

function AnalyticsPanels({
  analytics,
  loading,
  error,
}: {
  analytics: DeviceAnalytics | null;
  loading: boolean;
  error: string | null;
}) {
  const deviceTypes: DeviceType[] = ["router", "switch", "server"];
  const maxDeviceCount = Math.max(
    0,
    ...(analytics?.counts_by_type_and_status.map(
      (row) => row.count + (analytics.counts_by_type_and_status.find(
        (other) => other.device_type === row.device_type && other.status !== row.status,
      )?.count ?? 0),
    ) ?? []),
  );

  return (
    <section className="analytics-section" aria-label="Device and alert analytics">
      <div className="analytics-heading">
        <div>
          <p className="eyebrow">INSIGHTS</p>
          <h2>Device Analytics</h2>
        </div>
        <span className="analytics-source">Live data</span>
      </div>

      <div className="analytics-grid">
        <article className="analytics-card device-analytics-card">
          <div className="analytics-card-heading">
            <div>
              <h3>Devices by type and status</h3>
              <p>Online and offline device counts</p>
            </div>
          </div>
          {loading ? (
            <div className="analytics-message" role="status">
              <span className="spinner" aria-hidden="true" />
              Loading device analytics…
            </div>
          ) : error ? (
            <div className="analytics-message analytics-error" role="alert">{error}</div>
          ) : !analytics || analytics.total_devices === 0 ? (
            <div className="analytics-message">No device analytics available yet.</div>
          ) : (
            <>
              <div className="device-chart" aria-label="Stacked device counts by type">
                {deviceTypes.map((deviceType) => {
                  const online =
                    analytics.counts_by_type_and_status.find(
                      (row) => row.device_type === deviceType && row.status === "online",
                    )?.count ?? 0;
                  const offline =
                    analytics.counts_by_type_and_status.find(
                      (row) => row.device_type === deviceType && row.status === "offline",
                    )?.count ?? 0;
                  const total = online + offline;
                  const width = maxDeviceCount > 0 ? (total / maxDeviceCount) * 100 : 0;

                  return (
                    <div className="device-chart-row" key={deviceType}>
                      <div className="device-chart-label">
                        <span>{deviceType}</span>
                        <strong>{total}</strong>
                      </div>
                      <div
                        className="device-chart-track"
                        role="img"
                        aria-label={`${deviceType}: ${online} online, ${offline} offline`}
                      >
                        <div className="device-chart-bar" style={{ width: `${width}%` }}>
                          {online > 0 && (
                            <span
                              className="chart-segment online-segment"
                              style={{ width: `${(online / total) * 100}%` }}
                            />
                          )}
                          {offline > 0 && (
                            <span
                              className="chart-segment offline-segment"
                              style={{ width: `${(offline / total) * 100}%` }}
                            />
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
              <div className="chart-legend">
                <span><i className="legend-dot online-legend" />Online</span>
                <span><i className="legend-dot offline-legend" />Offline</span>
              </div>
            </>
          )}
        </article>

        <article className="analytics-card alert-analytics-card">
          <div className="analytics-card-heading">
            <div>
              <h3>Alert Analytics</h3>
              <p>Alert activity across your devices</p>
            </div>
          </div>
          {loading ? (
            <div className="analytics-message" role="status">
              <span className="spinner" aria-hidden="true" />
              Loading alert analytics…
            </div>
          ) : error ? (
            <div className="analytics-message analytics-error" role="alert">{error}</div>
          ) : !analytics ? (
            <div className="analytics-message">Alert analytics are unavailable.</div>
          ) : (
            <>
              <div className="alert-stat-grid">
                <div className="alert-stat">
                  <span>Total alerts</span>
                  <strong>{analytics.total_alerts}</strong>
                </div>
                <div className="alert-stat">
                  <span>Devices with repeated alerts</span>
                  <strong>{analytics.repeated_alert_devices.length}</strong>
                </div>
              </div>

              <div className="alert-list-section">
                <h4>Repeated-alert devices</h4>
                {analytics.repeated_alert_devices.length === 0 ? (
                  <p className="analytics-empty">No devices have repeated alerts.</p>
                ) : (
                  <div className="repeated-alert-list">
                    {analytics.repeated_alert_devices.map((device) => (
                      <div className="repeated-alert-row" key={device.device_id}>
                        <div>
                          <strong>{device.name}</strong>
                          <span>{device.device_id}</span>
                        </div>
                        <span className="alert-count-badge">{device.alert_count} alerts</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </article>
      </div>

      {!loading && !error && analytics && (
        <article className="analytics-card latest-alerts-card">
          <div className="analytics-card-heading">
            <div>
              <h3>Latest Alerts</h3>
              <p>Most recent alert for each device</p>
            </div>
            <span className="record-count">{analytics.latest_alerts.length} records</span>
          </div>
          {analytics.latest_alerts.length === 0 ? (
            <div className="analytics-message">No alerts have been recorded.</div>
          ) : (
            <div className="latest-alert-list">
              {analytics.latest_alerts.map((alert) => (
                <article className="latest-alert-item" key={alert.id}>
                  <span className="latest-alert-icon" aria-hidden="true">!</span>
                  <div className="latest-alert-copy">
                    <strong>{alert.message}</strong>
                    <span>{alert.device_id}</span>
                  </div>
                  <time dateTime={alert.timestamp}>
                    {Number.isNaN(Date.parse(alert.timestamp))
                      ? alert.timestamp
                      : new Date(alert.timestamp).toLocaleString()}
                  </time>
                </article>
              ))}
            </div>
          )}
        </article>
      )}
    </section>
  );
}

function SummaryCard({
  label,
  value,
  icon,
  tone,
  loading,
}: {
  label: string;
  value: number;
  icon: "grid" | "pulse" | "offline";
  tone: "violet" | "green" | "amber";
  loading: boolean;
}) {
  return (
    <article className="summary-card">
      <div className={`summary-icon ${tone}`} aria-hidden="true">
        {icon === "grid" ? "▦" : icon === "pulse" ? "⌁" : "◷"}
      </div>
      <div className="summary-copy">
        <p>{label}</p>
        <strong aria-live="polite">{loading ? "—" : value}</strong>
      </div>
      <span className={`summary-accent ${tone}`} aria-hidden="true" />
    </article>
  );
}

export default App;
