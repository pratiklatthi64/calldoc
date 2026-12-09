import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { AppRoutes } from "./App";

describe("CallDoc UI-01 & UI-02 app shell and clinical dashboard", () => {
  it("renders editorial home shell and primary navigation", () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AppRoutes />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole("heading", {
        name: /Clinic reception that answers every call/i,
      }),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "Book Appointment" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Dashboard" })).toBeTruthy();
  });

  it("renders schedule, linked reception evidence, and patient profile on /dashboard", () => {
    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <AppRoutes />
      </MemoryRouter>,
    );

    expect(screen.getByText(/Demo Mode \(UI-02\)/i)).toBeTruthy();
    expect(screen.getByText(/Linked Reception Evidence/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: /Patients/i }));
    expect(screen.getByText(/Patient Directory/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Ravi Kumar/i }));
    expect(screen.getByText("ravi.demo@example.com")).toBeTruthy();
  });

  it("renders loading, empty, and error states cleanly", () => {
    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <AppRoutes />
      </MemoryRouter>,
    );

    const stateSelect = screen.getByLabelText(/Preview state/i);
    fireEvent.change(stateSelect, { target: { value: "loading" } });
    expect(screen.getByText(/Loading clinic records/i)).toBeTruthy();

    fireEvent.change(stateSelect, { target: { value: "empty" } });
    expect(screen.getByText(/No records found/i)).toBeTruthy();

    fireEvent.change(stateSelect, { target: { value: "error" } });
    expect(screen.getByText(/Unable to load clinic data/i)).toBeTruthy();
  });
});
