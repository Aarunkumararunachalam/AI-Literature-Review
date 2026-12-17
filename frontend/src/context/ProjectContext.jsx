import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import api from '../api/client';
import { useAuth } from './AuthContext';

const ProjectContext = createContext(null);

export function ProjectProvider({ children }) {
  const { isAuthenticated } = useAuth();
  const [projects, setProjects] = useState([]);
  const [activeProjectId, setActiveProjectId] = useState(() => localStorage.getItem('sf_active_project') || '');
  const [loadingProjects, setLoadingProjects] = useState(false);

  const fetchProjects = useCallback(async () => {
    if (!isAuthenticated) {
      setProjects([]);
      return;
    }
    setLoadingProjects(true);
    try {
      const { data } = await api.get('/api/projects');
      setProjects(data);
      if (data.length > 0) {
        setActiveProjectId((prev) => {
          const valid = data.some((p) => p.id === prev);
          const next = valid ? prev : data[0].id;
          localStorage.setItem('sf_active_project', next);
          return next;
        });
      } else {
        setActiveProjectId('');
        localStorage.removeItem('sf_active_project');
      }
    } catch {
      // ignore on auth race
    } finally {
      setLoadingProjects(false);
    }
  }, [isAuthenticated]);

  useEffect(() => {
    fetchProjects();
  }, [fetchProjects]);

  const selectProject = (projectId) => {
    setActiveProjectId(projectId);
    if (projectId) {
      localStorage.setItem('sf_active_project', projectId);
    } else {
      localStorage.removeItem('sf_active_project');
    }
  };

  const activeProject = projects.find((p) => p.id === activeProjectId) || null;

  return (
    <ProjectContext.Provider
      value={{
        projects,
        activeProject,
        activeProjectId,
        selectProject,
        fetchProjects,
        loadingProjects,
      }}
    >
      {children}
    </ProjectContext.Provider>
  );
}

export function useProjects() {
  const ctx = useContext(ProjectContext);
  if (!ctx) throw new Error('useProjects must be used inside ProjectProvider');
  return ctx;
}
