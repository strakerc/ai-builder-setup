" Start NERDTree on startup with cursor in the file, not the file explorer
autocmd VimEnter * NERDTree | wincmd p

" Start NERDTree on the left
let g:NERDTreeWinPos = "left"

" Exit Vim if NERDTree is the only window remaining in the only tab.
autocmd BufEnter * if tabpagenr('$') == 1 && winnr('$') == 1 && exists('b:NERDTree') && b:NERDTree.isTabTree() | call feedkeys(":quit\<CR>:\<BS>") | endif
