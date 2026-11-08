import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Topbar from "./Topbar.jsx";

const { listReminderNotifications } = vi.hoisted(() => ({
  listReminderNotifications: vi.fn(),
}));

vi.mock("../services/reminderService.js", () => ({
  listReminderNotifications,
}));
vi.mock("../context/AuthContext.jsx", () => ({
  useAuth: () => ({ user: { full_name: "Career User" } }),
}));

describe("Topbar reminder notifications", () => {
  beforeEach(() => {
    listReminderNotifications.mockResolvedValue({
      notifications: [
        {
          notification_id: "reminder-5",
          message: "Reminder due: Follow up",
          reminder: {
            id: 5,
            actionable_at: "2030-03-10T09:00:00Z",
            timezone: "UTC",
            application: null,
          },
        },
      ],
      total: 1,
      delivered: false,
    });
  });

  it("loads the due feed and does not imply delivery or read tracking", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <Topbar onMenuClick={() => {}} />
      </MemoryRouter>,
    );

    await user.click(screen.getByRole("button", { name: "Due reminders" }));
    expect(await screen.findByText("Reminder due: Follow up")).toBeTruthy();
    expect(screen.getByText(/no delivery or read status/)).toBeTruthy();
    expect(listReminderNotifications).toHaveBeenCalledWith(
      expect.objectContaining({ limit: 20 }),
    );
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(
      screen.getByRole("link", { name: "View profile for Career User" }),
    ).toBeTruthy();
  });

  it("closes the reminder panel with Escape and returns focus to its trigger", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <Topbar onMenuClick={() => {}} />
      </MemoryRouter>,
    );

    const trigger = screen.getByRole("button", { name: "Due reminders" });
    await user.click(trigger);
    expect(await screen.findByRole("region", { name: "Due reminder notifications" })).toBeTruthy();
    await user.keyboard("{Escape}");

    expect(
      screen.queryByRole("region", { name: "Due reminder notifications" }),
    ).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });
});
