import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { CitationMarker } from '@/components/chat/citation-marker';
import { SourcePanel } from '@/components/sources/source-panel';
import { ProcessingStatusBadge } from '@/components/documents/processing-status';
import { Citation } from '@/lib/types';

const sampleCitation: Citation = {
  source_id: 'chunk-uuid-12345678',
  document_id: 'doc-uuid-1',
  document_filename: 'raft_consensus.pdf',
  page: 3,
  quote: 'Election timeouts are chosen randomly from a fixed interval of 150ms to 300ms.',
  is_valid: true,
  is_supported: true,
};

describe('CitationMarker', () => {
  it('renders 1-based badge and invokes onSelect when clicked', () => {
    const onSelect = vi.fn();
    render(<CitationMarker citation={sampleCitation} index={0} onSelect={onSelect} />);

    const btn = screen.getByRole('button', { name: /\[1\]/i });
    expect(btn).toBeInTheDocument();

    fireEvent.mouseEnter(btn);
    expect(screen.getByText('raft_consensus.pdf')).toBeInTheDocument();
    expect(screen.getByText('Verified quote')).toBeInTheDocument();

    fireEvent.click(btn);
    expect(onSelect).toHaveBeenCalledWith(sampleCitation);
  });
});

describe('SourcePanel', () => {
  it('renders citation grounding badges and verbatim quote', () => {
    const onClose = vi.fn();
    render(<SourcePanel citation={sampleCitation} onClose={onClose} />);

    expect(screen.getByText('Citation Inspector')).toBeInTheDocument();
    expect(screen.getByText('raft_consensus.pdf')).toBeInTheDocument();
    expect(screen.getByText('Page 3')).toBeInTheDocument();
    expect(screen.getByText('Valid Context Passage')).toBeInTheDocument();
    expect(screen.getByText('Verbatim Quote Support')).toBeInTheDocument();
    expect(screen.getByText(/150ms to 300ms/i)).toBeInTheDocument();
  });

  it('renders nothing when citation is null', () => {
    const { container } = render(<SourcePanel citation={null} onClose={vi.fn()} />);
    expect(container.firstChild).toBeNull();
  });
});

describe('ProcessingStatusBadge', () => {
  it('renders Ready, Processing, Queued, and Failed badges', () => {
    const { rerender } = render(<ProcessingStatusBadge status="ready" />);
    expect(screen.getByText('Ready')).toBeInTheDocument();

    rerender(<ProcessingStatusBadge status="processing" />);
    expect(screen.getByText('Processing')).toBeInTheDocument();

    rerender(<ProcessingStatusBadge status="queued" />);
    expect(screen.getByText('Queued')).toBeInTheDocument();

    rerender(<ProcessingStatusBadge status="failed" errorCode="SCANNED_PDF_NO_TEXT" />);
    expect(screen.getByText('Failed')).toHaveAttribute('title', 'SCANNED_PDF_NO_TEXT');
  });
});
