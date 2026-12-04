/** Muted department colours shared by the minimap and the UI (natural palette). */

export const DEPARTMENT_COLOURS: Record<string, string> = {
  "Emergency Department": "#e2c9b4",
  "Radiology Department": "#cfd6d4",
  "Labs Department": "#d3dbcc",
  "Clinics Department": "#e6dcc8",
  "Main Entrance": "#ece5d6",
  Pharmacy: "#bfcfc5",
  "Inpatient Rooms": "#ddd1bf",
};

export function departmentColour(department: string | null | undefined): string {
  return (department && DEPARTMENT_COLOURS[department]) || "#e4ded2";
}

export const ROLE_COLOURS: Record<string, string> = {
  doctor: "#f4f2ec",
  nurse: "#7f9db8",
  patient: "#b9c7cf",
  visitor: "#8d7a68",
  child: "#c9a96a",
};
