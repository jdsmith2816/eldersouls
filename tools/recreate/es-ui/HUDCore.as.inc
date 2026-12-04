   function IsESUIElement(clip)
   {
      return clip == this.Health || clip == this.Magica || clip == this.Stamina || clip == this.CompassShoutMeterHolder;
   }
   function InitESUI()
   {
      if(this.ESUI != undefined)
      {
         return;
      }
      var signet = this.attachMovie("ESUI_Signet","ESUI_Signet",this.getNextHighestDepth());
      this.Health.gotoAndStop("Pause");
      this.Magica.gotoAndStop("Pause");
      this.Stamina.gotoAndStop("Pause");
      this.ESUI = {alpha:0,from:0,target:100,staminaAlpha:0,staminaFrom:0,staminaTarget:100,start:getTimer(),maxima:[100,100,100],rows:[
         {clip:signet,x:66,y:39,width:79.2,height:79.2},
         {clip:this.Health,meter:this.Health.HealthMeter_mc,x:137.2,y:59.75,width:664,height:14.8,stat:0},
         {clip:this.Magica,meter:this.Magica.MagickaMeter_mc,flash:this.Magica.MagickaFlashInstance,x:137.2,y:72.3,width:664,height:14.25,stat:1},
         {clip:this.Stamina,meter:this.Stamina.StaminaMeter_mc,flash:this.Stamina.StaminaFlashInstance,x:137.2,y:83.3,width:664,height:15.15,stat:2},
         {clip:this.CompassShoutMeterHolder,reference:this.CompassShoutMeterHolder.Compass.CompassFrame,x:141.265,y:31.97,width:254.555,height:25.2}
      ]};
      this.InitESUINative();
      var i = 0;
      while(i < this.ESUI.rows.length)
      {
         var row = this.ESUI.rows[i];
         if(row.stat != undefined)
         {
            row.frame = row.clip.attachMovie("ESUI_BarFrame","ESUIFrame",row.meter.getDepth() - 1);
            row.reference = row.frame;
            row.fill = row.stat == 0 ? row.meter.HealthLeft.ESUIFill : row.meter.ESUIFill;
            if(row.flash != undefined)
            {
               row.flashBounds = row.flash.getBounds(row.flash);
            }
         }
         if(row.reference == undefined)
         {
            row.reference = row.clip;
         }
         row.bounds = row.reference.getBounds(row.clip);
         row.baseWidth = row.bounds.xMax - row.bounds.xMin;
         row.baseHeight = row.bounds.yMax - row.bounds.yMin;
         if(row.height == undefined)
         {
            row.height = row.width * row.baseHeight / row.baseWidth;
         }
         i = i + 1;
      }
      this.ESUIReady = true;
      var controller = this.createEmptyMovieClip("ESUIController",this.getNextHighestDepth());
      controller.owner = this;
      controller.onEnterFrame = function()
      {
         this.owner.ApplyESUIPreset();
         this.owner.UpdateESUI();
      };
      this.SetESUIVisibility(this.CheckAgainstHudMode(this.Health),this.CheckAgainstHudMode(this.Stamina));
      this.UpdateESUI();
   }
   function SetESUIMaxima(health, magicka, stamina)
   {
      this.InitESUI();
      this.ESUI.maxima = [health,magicka,stamina];
      this.LayoutESUI();
   }
   function SetESUIVisibility(visible, staminaVisible)
   {
      if(this.ESUI == undefined)
      {
         return;
      }
      var target = visible ? 100 : 0;
      var staminaTarget = staminaVisible ? target : 0;
      if(this.ESUI.target != target || this.ESUI.staminaTarget != staminaTarget)
      {
         this.ESUI.from = this.ESUI.alpha;
         this.ESUI.target = target;
         this.ESUI.staminaFrom = this.ESUI.staminaAlpha;
         this.ESUI.staminaTarget = staminaTarget;
         this.ESUI.start = getTimer();
      }
   }
   function LayoutESUI()
   {
      var rect = Stage.visibleRect;
      var width = Math.min(rect.width,rect.height * 16 / 9);
      var height = Math.min(rect.height,rect.width * 9 / 16);
      var scale = width / 1280;
      this.ESUI.content = {x:rect.x + (rect.width - width) / 2,y:rect.y + (rect.height - height) / 2,width:width,height:height,scale:scale};
      this.LayoutESUINative();
      var i = 0;
      while(i < this.ESUI.rows.length)
      {
         var row = this.ESUI.rows[i];
         var drawWidth = row.width;
         if(row.stat != undefined)
         {
            drawWidth = 24 + 640 * Math.min(1,Math.max(0,this.ESUI.maxima[row.stat] / 950));
         }
         var origin = {x:this.ESUI.content.x + row.x * scale,y:this.ESUI.content.y + row.y * scale};
         var extent = {x:origin.x + drawWidth * scale,y:origin.y + row.height * scale};
         row.clip._parent.globalToLocal(origin);
         row.clip._parent.globalToLocal(extent);
         if(row.stat != undefined)
         {
            row.clip._xscale = 100 * (extent.x - origin.x) / drawWidth;
            row.clip._yscale = 100 * (extent.y - origin.y) / row.height;
            row.clip._x = origin.x;
            row.clip._y = origin.y;
            row.frame._yscale = 100 * row.height / 28;
            row.frame.Center._xscale = 100 * (drawWidth - 24) / 401;
            row.frame.Right._x = drawWidth - 12;
            this.LayoutESUIBarLayer(row.meter,row.fill.getBounds(row.meter),12,row.height * 7 / 28,drawWidth - 24,row.height * 17 / 28);
            if(row.flash != undefined)
            {
               this.LayoutESUIBarLayer(row.flash,row.flashBounds,12,row.height * 7 / 28,drawWidth - 24,row.height * 17 / 28);
            }
         }
         else
         {
            row.clip._xscale = 100 * (extent.x - origin.x) / row.baseWidth;
            row.clip._yscale = 100 * (extent.y - origin.y) / row.baseHeight;
            var bounds = row.reference.getBounds(row.clip._parent);
            row.clip._x += origin.x - bounds.xMin;
            row.clip._y += origin.y - bounds.yMin;
         }
         row.drawWidth = drawWidth;
         i = i + 1;
      }
   }
   function LayoutESUIBarLayer(clip, bounds, x, y, width, height)
   {
      clip._xscale = 100 * width / (bounds.xMax - bounds.xMin);
      clip._yscale = 100 * height / (bounds.yMax - bounds.yMin);
      clip._x = x - bounds.xMin * clip._xscale / 100;
      clip._y = y - bounds.yMin * clip._yscale / 100;
   }
   function GetESUIBarMetrics(index, pieceIndex)
   {
      var row = this.ESUI.rows[index + 1];
      var fill = row.fill;
      var names = ["Left","Center","Right","Fill"];
      var clips = [row.frame.Left,row.frame.Center,row.frame.Right,fill];
      var result = {name:["Health","Magicka","Stamina"][index],pieces:[]};
      var i = 0;
      while(i < clips.length)
      {
         var bounds = clips[i].getBounds(clips[i]._parent);
         var minimum = {x:bounds.xMin,y:bounds.yMin};
         var maximum = {x:bounds.xMax,y:bounds.yMax};
         clips[i]._parent.localToGlobal(minimum);
         clips[i]._parent.localToGlobal(maximum);
         result.pieces.push({name:names[i],xMin:Math.min(minimum.x,maximum.x),yMin:Math.min(minimum.y,maximum.y),xMax:Math.max(minimum.x,maximum.x),yMax:Math.max(minimum.y,maximum.y)});
         i = i + 1;
      }
      if(pieceIndex != undefined)
      {
         return result.pieces[pieceIndex];
      }
      return result;
   }
   function UpdateESUI()
   {
      if(this.ESUI == undefined)
      {
         return;
      }
      this.Health.gotoAndStop("Pause");
      this.Magica.gotoAndStop("Pause");
      this.Stamina.gotoAndStop("Pause");
      var fraction = Math.min(1,(getTimer() - this.ESUI.start) / 400);
      this.ESUI.alpha = this.ESUI.from + (this.ESUI.target - this.ESUI.from) * fraction;
      this.ESUI.staminaAlpha = this.ESUI.staminaFrom + (this.ESUI.staminaTarget - this.ESUI.staminaFrom) * fraction;
      var i = 0;
      while(i < this.ESUI.rows.length)
      {
         var clip = this.ESUI.rows[i].clip;
         var alpha = i == 3 ? this.ESUI.staminaAlpha : this.ESUI.alpha;
         var target = i == 3 ? this.ESUI.staminaTarget : this.ESUI.target;
         clip._visible = alpha > 0 || target > 0;
         clip._alpha = alpha;
         i = i + 1;
      }
      this.LayoutESUI();
   }
   function GetESUIMetrics(index)
   {
      var rect = Stage.visibleRect;
      var result = {visibleRect:{x:rect.x,y:rect.y,width:rect.width,height:rect.height},content:this.ESUI.content,maxima:this.ESUI.maxima,alpha:this.ESUI.alpha,rows:[]};
      var names = ["Signet","Health","Magicka","Stamina","Compass"];
      var i = 0;
      while(i < this.ESUI.rows.length)
      {
         var row = this.ESUI.rows[i];
         var bounds = row.reference.getBounds(row.clip._parent);
         var minimum = {x:bounds.xMin,y:bounds.yMin};
         var maximum = {x:bounds.xMax,y:bounds.yMax};
         row.clip._parent.localToGlobal(minimum);
         row.clip._parent.localToGlobal(maximum);
         result.rows.push({name:names[i],canonicalX:row.x,canonicalY:row.y,canonicalWidth:row.drawWidth,xMin:minimum.x,yMin:minimum.y,xMax:maximum.x,yMax:maximum.y,alpha:row.clip._alpha,visible:row.clip._visible});
         i = i + 1;
      }
      if(index != undefined)
      {
         return result.rows[index];
      }
      return result;
   }
   function ResolveESUIClip(names)
   {
      var clip = this._parent;
      var i = 0;
      while(i < names.length && clip != undefined)
      {
         clip = clip[names[i]];
         i = i + 1;
      }
      return clip;
   }
   function InitESUINative()
   {
      var preset = ESUI_NATIVE_PRESET;
      this.ESUI.nativeRows = preset.rows;
      this.ESUI.nativeWrites = preset.writes;
   }
   function ApplyESUIPreset()
   {
      var writes = this.ESUI.nativeWrites;
      if(writes == undefined)
      {
         return;
      }
      var fields = ["_x","_y","_xscale","_yscale","_alpha","_rotation","_visible"];
      var i = 0;
      while(i < writes.length)
      {
         var write = writes[i];
         var clip = this.ResolveESUIClip(write.tokens);
         if(clip != undefined)
         {
            var j = 0;
            while(j < fields.length)
            {
               var field = fields[j];
               if(write.properties[field] != undefined)
               {
                  clip[field] = write.properties[field];
               }
               j = j + 1;
            }
         }
         i = i + 1;
      }
      delete this.ESUI.nativeWrites;
   }
   function LayoutESUINative()
   {
      var content = this.ESUI.content;
      var i = 0;
      while(i < this.ESUI.nativeRows.length)
      {
         var row = this.ESUI.nativeRows[i];
         var clip = this.ResolveESUIClip(row.tokens);
         if(clip != undefined && !this.IsESUIElement(clip) && row.owner == undefined)
         {
            if(row.configuredClip != clip)
            {
               if(row.alpha != undefined)
               {
                  clip._alpha = row.alpha;
               }
               clip._rotation = row.rotation;
               row.configuredClip = clip;
            }
            var point = {x:content.x + row.x * content.scale,y:content.y + row.y * content.scale};
            clip._parent.globalToLocal(point);
            clip._xscale = row.scaleX * content.scale;
            clip._yscale = row.scaleY * content.scale;
            clip._x = point.x;
            clip._y = point.y;
         }
         i = i + 1;
      }
   }
   function GetESUINativeMetrics(index)
   {
      var row = this.ESUI.nativeRows[index];
      var clip = this.ResolveESUIClip(row.tokens);
      var point = {x:clip._x,y:clip._y};
      clip._parent.localToGlobal(point);
      return {path:row.path,owner:row.owner,canonicalX:row.x,canonicalY:row.y,scaleX:clip._xscale,scaleY:clip._yscale,alpha:clip._alpha,visible:clip._visible,x:point.x,y:point.y,available:clip != undefined};
   }
