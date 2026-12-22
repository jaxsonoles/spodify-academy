import { lazy, Suspense } from "react";
import { createBrowserRouter, Link, Outlet, RouterProvider } from "react-router-dom";
import { Compass } from "lucide-react";
import { Shell, Toasts } from "./components/Shell";
import { Empty } from "./components/ui";
import { JobsProvider } from "./hooks/jobs";
import Home from "./pages/Home";

const Search = lazy(() => import("./pages/Search"));
const Episode = lazy(() => import("./pages/Episode"));
const Player = lazy(() => import("./pages/Player"));
const Results = lazy(() => import("./pages/Results"));
const Library = lazy(() => import("./pages/Library"));
const Subject = lazy(() => import("./pages/Subject"));
const Review = lazy(() => import("./pages/Review"));
const Profile = lazy(() => import("./pages/Profile"));
const Settings = lazy(() => import("./pages/Settings"));

function Root() {
  return (
    <JobsProvider>
      <Suspense fallback={null}>
        <Outlet />
      </Suspense>
      <Toasts />
    </JobsProvider>
  );
}

function NotFound() {
  return (
    <div className="page top-pad">
      <Empty icon={<Compass size={32} />} title="Page not found" actions={<Link to="/" className="btn btn-white">Go home</Link>}>
        We can't find that page.
      </Empty>
    </div>
  );
}

const router = createBrowserRouter([
  {
    element: <Root />,
    children: [
      {
        element: (
          <Shell>
            <Suspense fallback={null}>
              <Outlet />
            </Suspense>
          </Shell>
        ),
        children: [
          { path: "/", element: <Home /> },
          { path: "/search", element: <Search /> },
          { path: "/review", element: <Review /> },
          { path: "/library", element: <Library /> },
          { path: "/episodes/:id", element: <Episode /> },
          { path: "/subjects/:id", element: <Subject /> },
          { path: "/profile", element: <Profile /> },
          { path: "/settings", element: <Settings /> },
          { path: "*", element: <NotFound /> },
        ],
      },
      { path: "/play/:attemptId", element: <Player /> },
      { path: "/results/:attemptId", element: <Results /> },
    ],
  },
], {
  future: { v7_relativeSplatPath: true, v7_fetcherPersist: true, v7_normalizeFormMethod: true, v7_partialHydration: true, v7_skipActionErrorRevalidation: true },
});

export default function App() {
  return <RouterProvider router={router} future={{ v7_startTransition: true }} />;
}
