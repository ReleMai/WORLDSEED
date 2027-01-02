"""Shared, observational item-browser drawing and inventory layout."""
from __future__ import annotations

from worldseed.content.item_catalog import ITEM_TYPE_LABELS
from worldseed.ui.field_style import tile, GOLD, RULE, INK


class ItemPanelMixin:
    def _panel_surface(self, rect):
        pg=self.pg
        pg.draw.rect(self.screen,self._theme['panel'],rect,border_radius=6)
        pg.draw.rect(self.screen,RULE,rect,1,border_radius=6)
        pg.draw.line(self.screen,GOLD,(rect.x+12,rect.y),(rect.x+min(rect.w-9,44),rect.y))

    def _empty_panel_note(self, rect, title, message):
        """An empty list is a hint, never an item card or a pointer target."""
        area=rect.inflate(-32,-24)
        heading=self._panel_text(title,area,font=self.font,color=self._theme['accent'])
        area.y+=heading+10
        area.height=max(0,area.height-heading-10)
        self._panel_text(message,area)

    def _panel_wrap(self, text, font, width):
        """Cache only line breaks. Colors, clipping and click targets remain live."""
        if font is not self.small_font or len(text) > 256:
            return self._wrap_pixel_text(text, font, width)
        if getattr(self, '_panel_wrap_font', None) is not font:
            self._panel_wrap_font = font
            self._panel_wrap_cache = {}
        cache = self._panel_wrap_cache
        key = (text, width)
        if key not in cache:
            # Two short labels per learned recipe, plus shared controls.
            if len(cache) >= 1024:
                cache.pop(next(iter(cache)))
            cache[key] = self._wrap_pixel_text(text, font, width)
        return cache[key]

    def _panel_text(self, text, rect, font=None, color=None, max_lines=None, *, center=False):
        rect=self.pg.Rect(rect);font=font or self.small_font
        lines=self._panel_wrap(str(text),font,max(1,rect.w))
        limit=max(0,rect.h//font.get_linesize())
        if max_lines is not None:limit=min(limit,max_lines)
        shown=lines[:limit]
        if shown and len(lines)>limit:
            shown[-1]=self._fit_ui_text(shown[-1]+'…',font,rect.w)
        old=self.screen.get_clip();self.screen.set_clip(rect.clip(old))
        for index,line in enumerate(shown):
            ink=font.render(line,True,color or self._theme['text'])
            self.screen.blit(ink,(rect.centerx-ink.get_width()//2 if center else rect.x,rect.y+index*font.get_linesize()))
        self.screen.set_clip(old)
        return len(shown)*font.get_linesize()

    def _panel_item_sprite(self, iid, rect, material='', *, fitting=''):
        """Normalize transparent export margins without stretching item art."""
        rect=self.pg.Rect(rect)
        path=self._visuals.resolve(self._visuals.ref('items',iid))
        cache=getattr(self,'_panel_icon_cache',None)
        if cache is None:cache=self._panel_icon_cache={}
        key=(str(path),rect.w,rect.h)
        if material:
            key += (iid,material)
        if fitting:
            key += (fitting,)
        if key not in cache:
            if len(cache)>=192:cache.pop(next(iter(cache)))
            try:
                source=self.pg.image.load(str(path)).convert_alpha()
                if material:
                    from worldseed.presentation.material_finishes import finish
                    source=finish(self.pg,source,iid,material)
                if fitting:
                    from .gear_browser import fitting_icon
                    source=fitting_icon(self.pg,source,iid,fitting)
                bounds=source.get_bounding_rect(min_alpha=8)
                if bounds.w and bounds.h:
                    source=source.subsurface(bounds)
                    ratio=min(max(1,rect.w-8)/source.get_width(),max(1,rect.h-8)/source.get_height())
                    cache[key]=self.pg.transform.smoothscale(source,(max(1,round(source.get_width()*ratio)),max(1,round(source.get_height()*ratio))))
                else:cache[key]=None
            except (OSError,self.pg.error,TypeError):cache[key]=None
        return cache[key]

    def _panel_item_icon(self, iid, rect, material='', *, fitting=''):
        rect=self.pg.Rect(rect)
        sprite=self._panel_item_sprite(iid, rect, material, fitting=fitting)
        if sprite is not None:self.screen.blit(sprite,sprite.get_rect(center=rect.center))
        else:self._panel_text('?',rect,color=self._theme['muted'])

    def _panel_scrollbar(self, rect, start, capacity, total):
        pg=self.pg;rect=pg.Rect(rect);maximum=max(0,total-capacity)
        if not maximum:return
        self._button((rect.x,rect.y,rect.w,20),'↑','UI_SCROLL:'+str(max(0,start-capacity)))
        self._button((rect.x,rect.bottom-20,rect.w,20),'↓','UI_SCROLL:'+str(min(maximum,start+capacity)))
        track=pg.Rect(rect.x,rect.y+24,rect.w,max(1,rect.h-48))
        pg.draw.rect(self.screen,(13,19,21),track,border_radius=5)
        thumb_h=min(track.h,max(24,round(track.h*capacity/max(1,total))))
        top=track.y+round((track.h-thumb_h)*min(maximum,start)/maximum)
        pg.draw.rect(self.screen,self._theme['accent'],(track.x+3,top,max(2,track.w-6),thumb_h),border_radius=4)
        self._panel_scroll_track=(track,maximum,thumb_h)
        self._ui_target(track,'UI_SCROLL_TRACK')

    def _panel_detail(self, key, rect, lines):
        """Scroll all detail content above pinned action controls, with clipping."""
        pg=self.pg;rect=pg.Rect(rect);states=getattr(self,'_panel_detail_states',None)
        if states is None:states=self._panel_detail_states={}
        if key not in states:
            if len(states)>=32:states.pop(next(iter(states)))
            states[key]=0
        flow=[];content_w=max(1,rect.w-19)
        for entry in lines:
            kind=entry[0]
            if kind in ('item','book'):
                _,iid,text,color=entry[:4]
                amount = entry[5] if len(entry)>5 else ''
                reserve = self.small_font.size(amount)[0] if amount else 0
                wrapped=self._panel_wrap(str(text),self.small_font,max(1,content_w-46-reserve))
                icon = (iid,entry[4] if len(entry)>4 else '') if kind=='item' else iid
                flow.append(('cost' if amount else kind,icon,wrapped,color,
                             max(30 if amount else 42,len(wrapped)*18)+6,amount))
            elif kind=='heading':
                flow.append((kind,'',[entry[1]],entry[2],29,entry[3]))
            else:
                _,text,color=entry[:3]
                for line in self._panel_wrap(str(text),self.small_font,content_w):
                    flow.append(('text','',[line],color,20,entry[3] if len(entry)>3 else None))
        height=sum(row[4] for row in flow);maximum=max(0,height-rect.h)
        offset=min(maximum,states[key]);states[key]=offset
        self._panel_detail_view=(key,rect,maximum)
        yy=rect.y-offset;old=self.screen.get_clip();self.screen.set_clip(rect.clip(old))
        for kind,iid,wrapped,color,rh,token in flow:
            if yy+rh>rect.y and yy+self.small_font.get_height()<=rect.bottom:
                xx=rect.x
                if kind in ('heading','cost'):
                    if kind=='heading':
                        pg.draw.line(self.screen,RULE,(xx,yy+3),(xx+content_w,yy+3))
                    else:
                        self._panel_item_icon(iid[0],pg.Rect(xx,yy,34,34),iid[1])
                        xx+=40
                    ink = self.small_font.render(token,True,color if kind=='cost' else self._theme['muted'])
                    self.screen.blit(ink,ink.get_rect(midright=(rect.x+content_w,yy+rh//2+2)))
                    for i,line in enumerate(wrapped):
                        ink=self.small_font.render(line,True,color)
                        self.screen.blit(ink,(xx,yy+rh//2-len(wrapped)*9+i*18+2))
                    yy+=rh
                    continue
                if token:
                    hit=pg.Rect(xx,yy,content_w,rh).clip(rect)
                    if hit.height >= self.small_font.get_height():
                        if hit.collidepoint(self._last_mouse):
                            pg.draw.rect(self.screen,self._theme['edge'],hit)
                        self._ui_target(hit,token)
                if kind=='book':
                    from .volume_slots import draw_cover
                    draw_cover(self,pg.Rect(xx,yy,40,40),iid['name'],iid['read'])
                    xx+=46
                elif kind=='item':
                    self._panel_item_icon(iid[0],pg.Rect(xx,yy,40,40),iid[1])
                    xx+=46
                for i,line in enumerate(wrapped):self.screen.blit(self.small_font.render(line,True,color),(xx,yy+i*18))
            yy+=rh
        self.screen.set_clip(old)
        self._panel_detail_track=None
        if maximum:
            track=pg.Rect(rect.right-10,rect.y,8,rect.h);thumb_h=min(track.h,max(18,round(track.h*rect.h/max(1,height))))
            top=track.y+round((track.h-thumb_h)*offset/maximum)
            pg.draw.rect(self.screen,self._theme['edge'],track,border_radius=4)
            pg.draw.rect(self.screen,self._theme['accent'],(track.x,top,track.w,thumb_h),border_radius=4)
            self._panel_detail_track=(track,key,maximum,thumb_h)
            self._ui_target(track,'UI_DETAIL_TRACK')

    def _panel_scroll_pointer(self, token):
        detail=token=='UI_DETAIL_TRACK'
        state=getattr(self,'_panel_detail_track' if detail else '_panel_scroll_track',None)
        if not state:return 'UI_REDRAW'
        if detail:track,key,maximum,thumb_h=state
        else:track,maximum,thumb_h=state
        ratio=(self._last_mouse[1]-track.y-thumb_h/2)/max(1,track.h-thumb_h)
        offset=max(0,min(maximum,round(ratio*maximum)))
        if detail:
            self._panel_detail_states[key]=offset
            return 'UI_REDRAW'
        return 'UI_SCROLL:'+str(offset)

    def _panel_reset_input_regions(self):
        self._panel_scroll_track=None;self._panel_detail_track=None;self._panel_detail_view=None
        self._inventory_desc_rect=None;self._inventory_desc_track=None

    def _inventory_browser_geometry(self):
        pg=self.pg;p=self._floating_panel_state('inventory_unified');x,y,w,h=(p[k] for k in ('x','y','w','h'))
        cw=w-32;dw=max(238,min(302,round(cw*.34)))
        body=pg.Rect(x+16,y+140,cw,h-188)
        grid=pg.Rect(body.x,body.y,body.w-dw-12,body.h)
        detail=pg.Rect(grid.right+12,body.y,dw,body.h)
        columns=max(1,min(6,(grid.w-34)//87))
        capacity=columns*max(1,(grid.h-58)//106)
        return {'body':body,'grid':grid,'detail':detail,'columns':columns,'capacity':capacity}

    def menu_grid_columns(self, presentation):
        if presentation=='discovery_pot':return self._discovery_browser_geometry()['columns']
        if presentation=='salvaging_unified':return self._salvage_browser_geometry()['columns']
        return self._inventory_browser_geometry()['columns'] if presentation=='inventory_unified' else 1

    @staticmethod
    def _inventory_action_amount(data, iid, item):
        # Arrow and context selection can move before the app rebuilds data.
        amount=data.get('action_amount',1) if iid==data.get('selected_item_id',iid) else 1
        return max(1,min(int(amount),int(item.get('count',1))))

    def _present_inventory_unified(self,title,rows,selected,*,subtitle='',breadcrumb='',footer='',page_start=0,total=None,data=None):
        from .item_inspection import mark, description
        from .fieldbook import tab, badge as medallion
        from .leatherwork import button, pocket, HONEY, pack_header, slot
        from .volume_slots import draw_cover
        data=data or {};pg=self.pg;screen=self.screen;th=self._theme;items=data.get('items',{})
        x,y,w,h,cx,cy,cw=self._floating_feature_shell('inventory_unified','PACK','Inventory',show_heading=False)
        self._panel_reset_input_regions()
        pack_header(self, x, y, w, data)
        load = data.get('load')
        if load:
            band = "Over capacity" if load.mass > load.mass_limit else load.band+" load"
            extra = f" · +{load.extra_stamina} stamina per step" if load.extra_stamina else ""
            subtitle=f"{band} · {load.pace:.0%} pace{extra} · includes worn gear"
        if data.get('carcass'):
            subtitle=f"Carrying {data['carcass']} · +{load.extra_stamina} stamina per step · Actions → Craft, build & farm"
        filters=['all']+list(data.get('filter_categories') or []);per=6;page=min(max(0,int(data.get('filter_page',0))),(len(filters)-1)//per)
        visible=filters[page*per:(page+1)*per];paged=len(filters)>per
        width=(cw-(78 if paged else 0)-5*(len(visible)-1))//max(1,len(visible))
        for i,cat in enumerate(visible):
            r=pg.Rect(cx+i*(width+5),y+90,width,29);active=cat==data.get('active_filter','all')
            label='All items' if cat=='all' else ITEM_TYPE_LABELS.get(cat,cat.replace('_',' ').title())
            tab(self,r,label,active,'UI_ACTION:filter:'+cat,size=14)
        if paged:
            button(self,(cx+cw-72,y+90,32,29),'‹','UI_ACTION:filter_page:prev');button(self,(cx+cw-34,y+90,32,29),'›','UI_ACTION:filter_page:next')
        geo=self._inventory_browser_geometry();grid=geo['grid'];detail=geo['detail'];columns=geo['columns']
        pocket(self,grid,well=True);pocket(self,detail,well=True)
        card_w=(grid.w-42-8*(columns-1))//columns
        def cell(i):
            return pg.Rect(grid.x+10+(i%columns)*(card_w+8),grid.y+32+(i//columns)*106,card_w,101)
        for i in range(geo['capacity']):
            box=cell(i)
            slot(self, box)
        if not rows or (len(rows)==1 and getattr(rows[0],'key',None)=='__empty__'):
            self._ui_context=None
            self._panel_text('BACKPACK',(grid.x+12,grid.y+10,grid.w-24,22),color=GOLD)
            empty_label='No matching items' if data.get('query') else 'No items in this category'
            self._empty_panel_note(detail,empty_label if items else 'Your pack is empty',
                'Clear Find or choose All items.' if items else 'Pick up loose items or gather a nearby resource. See Gear for worn items.')
            self._panel_text(subtitle or 'Drag the flap to move · Esc closes',(x+50,y+h-32,w-100,20),center=True)
            pg.display.flip();self.clock.tick(120)
            return
        if subtitle:
            self._panel_text(subtitle, (cx,y+122,cw,18), color=(243,209,160), max_lines=1)
        else:
            pg.draw.line(screen, (97,100,68), (cx,y+130), (cx+cw,y+130))
        self._panel_text('BACKPACK',(grid.x+12,grid.y+10,grid.w-24,22),color=HONEY)
        total=len(rows) if total is None else total
        counter=f'{page_start+1}–{page_start+len(rows)} / {total}'
        self._panel_text(counter,(grid.x+12,grid.bottom-23,grid.w-42,20),color=(213,184,147))
        hover=None
        for i,row in enumerate(rows):
            r=cell(i)
            if r.bottom>grid.bottom-26:break
            iid=getattr(row,'key','');m=items.get(iid,{});active=i==selected;over=r.collidepoint(self._last_mouse)
            slot(self, r, occupied=True, active=active, hover=over)
            icon=pg.Rect(r.centerx-29,r.y+1,58,58)
            if m.get('book_uid'):
                draw_cover(self,icon,m['name'],m['read'])
            else:
                self._panel_item_icon(m.get('iid',iid),icon,m.get('finish',''))
                if m.get('variants'):
                    from .item_inspection import stack_colors
                    stack_colors(self,r,m['variants'])
            name=str(m.get('name',getattr(row,'label',iid)))
            mark(self,r,m)
            from .item_inspection import color
            caption=name.split(' · ',1)[0] if m.get('book_uid') else name.split(" · Stolen")[0]
            self._panel_text(caption,(r.x+5,r.y+59,r.w-10,38),color=color(m),max_lines=2,center=True)
            tag=('Read' if m['read'] else 'New') if m.get('book_uid') else '×'+str(m.get('count',0))
            qty=self.small_font.render(tag,True,HONEY);badge=pg.Rect(r.right-qty.get_width()-12,r.y+5,qty.get_width()+8,19)
            pg.draw.rect(screen,(14,20,22),badge,border_radius=4);screen.blit(qty,(badge.x+4,badge.y+1))
            self._ui_target(r,f'UI_SELECT:{i}')
            if over:
                hint=f"{name} · {m.get('mass_kg',0):.2f} kg · {m.get('volume_l',0):.2f} L"
                if m.get('can_use'):hint+=' · '+m['use_label']
                hover=(hint,r,m.get("comparison"))
        self._panel_scrollbar((grid.right-24,grid.y+35,18,max(50,grid.h-62)),page_start,geo['capacity'],total)
        iid=data.get('selected_key') or data.get('selected_item_id')
        if not iid and rows and 0<=selected<len(rows):iid=getattr(rows[selected],'key','')
        m=items.get(iid,{})
        if m:
            action_top=detail.bottom-(136 if detail.h<280 else 146)
            lines=description(m,iid)
            top=detail.y+12
            if not m.get('book_uid') and action_top-top > 171:
                size=min(110,(action_top-top)//2)
                medallion(self,(detail.centerx,top+size//2),size,m.get('iid',iid),m.get('finish',''))
                top+=size+6
                title_text=m.get('name',iid)
                title_height=self._panel_text(title_text,(detail.x+8,top,detail.w-16,3*self.font.get_linesize()),
                                              font=self.font,color=color(m),center=True,max_lines=3)
                lines=lines[1:]
                top+=max(31,title_height+5)
            height=action_top-top-6+(54 if m.get('book_uid') else 0)
            self._panel_detail('inventory:'+iid,pg.Rect(detail.x+12,top,detail.w-24,max(18,height)),lines)
            if m.get('project'):
                button(self,(detail.x+12,action_top+60,detail.w-24,30),m.get("use_label","Resume work")+" [U]","UI_ACTION:use",prominent=True)
            else:
                if m.get('iid')!='core:book':
                    amount=self._inventory_action_amount(data,iid,m)
                    self._panel_text(f'Quantity  {amount} / {m.get("count",0)}',(detail.x+12,action_top,detail.w-24,20))
                    bw=(detail.w-39)//4
                    for i,(label,token) in enumerate((('−','qty_down'),('+','qty_up'),('Half','split'),('All','qty_all'))):
                        button(self,(detail.x+12+i*(bw+5),action_top+24,bw,27),label,'UI_ACTION:'+token)
                aw=(detail.w-29)//2
                def action(rect,label,token,enabled):
                    if enabled:button(self,rect,label,token,prominent=token=='UI_ACTION:use',destructive=token=='UI_ACTION:drop')
                    else:self._panel_text(label,pg.Rect(rect).inflate(-8,-8),color=(213,184,147),max_lines=1)
                use_label = str(m.get('use_label','Use')).removeprefix('Use · ')
                action((detail.x+12,action_top+60,aw,30),use_label+' [U]','UI_ACTION:use',m.get('can_use',False))
                action((detail.x+17+aw,action_top+60,aw,30),'Drop [X]','UI_ACTION:drop',not m.get('protected'))
                action((detail.x+17+aw,action_top+97,aw,30),'Unlock stack' if m.get('protected') else 'Protect stack','UI_ACTION:protect',True)
                action((detail.x+12,action_top+97,aw,30),'Store [E]' if data.get('near_storage') else 'No storage','UI_ACTION:store',bool(data.get('near_storage')))
        else:self._panel_text('Select an item to see its details.',detail.inflate(-24,-36),color=(213,184,147))
        self._panel_text('Right-click for actions   ·   Arrows to select   ·   Shift-click to store   ·   Esc closes',
                         (x+47,y+h-34,w-94,21),color=(238,206,157),center=True,max_lines=1)
        if hover and self._ui_context is None and hover[2]:
            from .gear_compare import draw
            draw(self,hover[2],hover[1])
        elif hover and self._ui_context is None:
            name,anchor,_=hover;tip_w=min(330,max(120,self.small_font.size(name)[0]+20));tip_h=22+18*len(self._wrap_pixel_text(name,self.small_font,tip_w-16))
            tip=pg.Rect(min(anchor.x,screen.get_width()-tip_w-8),min(anchor.bottom+6,screen.get_height()-tip_h-8),tip_w,tip_h)
            pg.draw.rect(screen,(12,16,17),tip,border_radius=5);pg.draw.rect(screen,th['edge_hi'],tip,1,border_radius=5)
            self._panel_text(name,tip.inflate(-16,-12))
        self._draw_item_context_popup(rows,data,selected)
        pg.display.flip();self.clock.tick(120)
